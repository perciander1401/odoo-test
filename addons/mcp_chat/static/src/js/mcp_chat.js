/** @odoo-module **/
/**
 * MCP Chat - JavaScript para la interaccion del chat
 * Soporta: texto, archivos adjuntos, mensajes de voz, captura de camara
 */

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, useRef, onMounted, onWillUnmount } from "@odoo/owl";

/**
 * Componente principal del widget de chat
 */
export class McpChatWidget extends Component {
    static template = "mcp_chat.ChatWidget";
    static props = {
        sessionId: { type: Number, optional: true },
    };

    setup() {
        this.rpc = useService("rpc");
        this.notification = useService("notification");

        this.state = useState({
            messages: [],
            inputValue: "",
            isLoading: false,
            sessionId: this.props.sessionId || null,
            // Voice recording
            isRecording: false,
            recordingTime: 0,
            // Camera
            showCamera: false,
            // Pending attachment (file, photo, or voice)
            pendingAttachment: null,
        });

        this.messagesContainer = useRef("messagesContainer");
        this.inputRef = useRef("chatInput");
        this.fileInputRef = useRef("fileInput");
        this.cameraVideoRef = useRef("cameraVideo");
        this.cameraCanvasRef = useRef("cameraCanvas");

        // Internal state (not reactive)
        this._mediaRecorder = null;
        this._audioChunks = [];
        this._recordingTimer = null;
        this._cameraStream = null;

        onMounted(() => {
            this.loadMessages();
            this.setupInputAutoResize();
        });

        onWillUnmount(() => {
            this._stopRecordingCleanup();
            this._stopCameraStream();
        });
    }

    // ==================== Input Handling ====================

    setupInputAutoResize() {
        const input = this.inputRef.el;
        if (input) {
            input.addEventListener("input", () => {
                input.style.height = "auto";
                input.style.height = Math.min(input.scrollHeight, 120) + "px";
            });
        }
    }

    onKeyDown(event) {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            this.sendMessage();
        }
    }

    // ==================== Messages ====================

    async loadMessages() {
        if (!this.state.sessionId) return;

        try {
            const result = await this.rpc("/mcp_chat/get_messages", {
                session_id: this.state.sessionId,
            });

            if (result.success) {
                this.state.messages = result.messages;
                this.scrollToBottom();
            }
        } catch (error) {
            console.error("Error loading messages:", error);
        }
    }

    async sendMessage() {
        const content = this.state.inputValue.trim();
        const pending = this.state.pendingAttachment;

        if ((!content && !pending) || this.state.isLoading) return;

        // Upload pending attachment first if exists
        let attachmentIds = [];
        if (pending) {
            try {
                const uploadResult = await this.rpc("/mcp_chat/upload_attachment", {
                    file_data: pending.data,
                    file_name: pending.name,
                    file_type: pending.mimeType,
                    session_id: this.state.sessionId,
                });

                if (uploadResult.success) {
                    attachmentIds.push(uploadResult.attachment.id);
                } else {
                    this.notification.add(
                        uploadResult.error || "Error uploading attachment",
                        { type: "danger" }
                    );
                    return;
                }
            } catch (error) {
                console.error("Error uploading attachment:", error);
                this.notification.add("Error uploading attachment", { type: "danger" });
                return;
            }
        }

        // Add user message to UI immediately
        const displayContent = content || (pending ? `[${pending.name}]` : "");
        const userMessage = {
            id: Date.now(),
            role: "user",
            content: displayContent,
            create_date: new Date().toISOString(),
        };
        this.state.messages.push(userMessage);
        this.state.inputValue = "";
        this.state.pendingAttachment = null;
        this.state.isLoading = true;
        this.scrollToBottom();

        try {
            const result = await this.rpc("/mcp_chat/send_message", {
                session_id: this.state.sessionId,
                content: content || (pending ? `[Voice message: ${pending.name}]` : ""),
                attachment_ids: attachmentIds.length ? attachmentIds : null,
            });

            if (result.success) {
                const lastUserMsg = this.state.messages.find(
                    (m) => m.id === userMessage.id
                );
                if (lastUserMsg && result.user_message) {
                    Object.assign(lastUserMsg, result.user_message);
                }

                if (result.assistant_message) {
                    this.state.messages.push(result.assistant_message);
                }
            } else {
                this.notification.add(
                    result.error || "Error al enviar el mensaje",
                    { type: "danger" }
                );
            }
        } catch (error) {
            console.error("Error sending message:", error);
            this.notification.add("Error de conexion", { type: "danger" });

            this.state.messages.push({
                id: Date.now(),
                role: "assistant",
                content: "Lo siento, hubo un error al procesar tu mensaje. Por favor, intenta de nuevo.",
                is_error: true,
                create_date: new Date().toISOString(),
            });
        } finally {
            this.state.isLoading = false;
            this.scrollToBottom();
        }
    }

    async clearMessages() {
        if (!confirm("Are you sure you want to delete all messages?")) {
            return;
        }

        try {
            const result = await this.rpc("/mcp_chat/clear_session", {
                session_id: this.state.sessionId,
            });

            if (result.success) {
                this.state.messages = [];
                this.notification.add("Messages deleted", { type: "success" });
            }
        } catch (error) {
            console.error("Error clearing messages:", error);
        }
    }

    // ==================== File Upload ====================

    triggerFileUpload() {
        const fileInput = this.fileInputRef.el;
        if (fileInput) {
            fileInput.value = "";
            fileInput.click();
        }
    }

    async onFileSelected(event) {
        const file = event.target.files[0];
        if (!file) return;

        // Check file size (20MB)
        if (file.size > 20 * 1024 * 1024) {
            this.notification.add("File too large. Maximum 20MB.", { type: "warning" });
            return;
        }

        const reader = new FileReader();
        reader.onload = (e) => {
            const base64 = e.target.result.split(",")[1];
            const isImage = file.type.startsWith("image/");

            this.state.pendingAttachment = {
                name: file.name,
                mimeType: file.type,
                data: base64,
                type: isImage ? "image" : "file",
                preview: isImage ? e.target.result : null,
            };
        };
        reader.readAsDataURL(file);
    }

    removePendingAttachment() {
        this.state.pendingAttachment = null;
    }

    // ==================== Voice Recording ====================

    async startRecording() {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            this._audioChunks = [];

            // Try webm first, fall back to other formats
            const mimeType = MediaRecorder.isTypeSupported("audio/webm")
                ? "audio/webm"
                : MediaRecorder.isTypeSupported("audio/ogg")
                ? "audio/ogg"
                : "audio/mp4";

            this._mediaRecorder = new MediaRecorder(stream, { mimeType });

            this._mediaRecorder.ondataavailable = (event) => {
                if (event.data.size > 0) {
                    this._audioChunks.push(event.data);
                }
            };

            this._mediaRecorder.onstop = () => {
                const audioBlob = new Blob(this._audioChunks, { type: mimeType });
                this._processAudioRecording(audioBlob, mimeType);
                // Stop all tracks
                stream.getTracks().forEach((track) => track.stop());
            };

            this._mediaRecorder.start();
            this.state.isRecording = true;
            this.state.recordingTime = 0;

            // Timer to show recording duration
            this._recordingTimer = setInterval(() => {
                this.state.recordingTime++;
                // Auto-stop after 120 seconds
                if (this.state.recordingTime >= 120) {
                    this.stopRecording();
                }
            }, 1000);
        } catch (error) {
            console.error("Error accessing microphone:", error);
            this.notification.add(
                "Could not access microphone. Please check permissions.",
                { type: "warning" }
            );
        }
    }

    stopRecording() {
        if (this._mediaRecorder && this._mediaRecorder.state === "recording") {
            this._mediaRecorder.stop();
        }
        this._stopRecordingCleanup();
    }

    _stopRecordingCleanup() {
        if (this._recordingTimer) {
            clearInterval(this._recordingTimer);
            this._recordingTimer = null;
        }
        this.state.isRecording = false;
    }

    async _processAudioRecording(audioBlob, mimeType) {
        const ext = mimeType.includes("webm")
            ? "webm"
            : mimeType.includes("ogg")
            ? "ogg"
            : "mp4";
        const fileName = `voice_${new Date().toISOString().slice(11, 19).replace(/:/g, "")}.${ext}`;

        // Convert blob to base64
        const reader = new FileReader();
        reader.onload = (e) => {
            const base64 = e.target.result.split(",")[1];

            this.state.pendingAttachment = {
                name: fileName,
                mimeType: mimeType,
                data: base64,
                type: "audio",
                preview: null,
            };

            // Auto-send voice messages
            this.sendMessage();
        };
        reader.readAsDataURL(audioBlob);
    }

    // ==================== Camera Capture ====================

    async openCamera() {
        try {
            this.state.showCamera = true;

            // Wait for DOM to render the video element
            await new Promise((resolve) => setTimeout(resolve, 100));

            const videoEl = this.cameraVideoRef.el;
            if (!videoEl) {
                this.notification.add("Camera element not found", { type: "danger" });
                this.state.showCamera = false;
                return;
            }

            this._cameraStream = await navigator.mediaDevices.getUserMedia({
                video: { facingMode: "environment" }, // Prefer rear camera on mobile
                audio: false,
            });

            videoEl.srcObject = this._cameraStream;
        } catch (error) {
            console.error("Error accessing camera:", error);
            this.state.showCamera = false;
            this.notification.add(
                "Could not access camera. Please check permissions.",
                { type: "warning" }
            );
        }
    }

    capturePhoto() {
        const videoEl = this.cameraVideoRef.el;
        const canvasEl = this.cameraCanvasRef.el;

        if (!videoEl || !canvasEl) return;

        // Set canvas size to video dimensions
        canvasEl.width = videoEl.videoWidth;
        canvasEl.height = videoEl.videoHeight;

        // Draw video frame to canvas
        const ctx = canvasEl.getContext("2d");
        ctx.drawImage(videoEl, 0, 0);

        // Convert to JPEG base64
        const dataUrl = canvasEl.toDataURL("image/jpeg", 0.85);
        const base64 = dataUrl.split(",")[1];

        const fileName = `photo_${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "")}.jpg`;

        this.state.pendingAttachment = {
            name: fileName,
            mimeType: "image/jpeg",
            data: base64,
            type: "image",
            preview: dataUrl,
        };

        this.closeCamera();
    }

    closeCamera() {
        this._stopCameraStream();
        this.state.showCamera = false;
    }

    _stopCameraStream() {
        if (this._cameraStream) {
            this._cameraStream.getTracks().forEach((track) => track.stop());
            this._cameraStream = null;
        }
    }

    // ==================== Helpers ====================

    scrollToBottom() {
        setTimeout(() => {
            const container = this.messagesContainer.el;
            if (container) {
                container.scrollTop = container.scrollHeight;
            }
        }, 100);
    }

    formatTime(isoDate) {
        if (!isoDate) return "";
        const date = new Date(isoDate);
        return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }

    getMessageClass(message) {
        let classes = "mcp-chat-message mcp-chat-message-" + message.role;
        if (message.is_error) {
            classes += " mcp-chat-message-error";
        }
        return classes;
    }

    getAttachmentIcon(att) {
        const mime = att.mimetype || "";
        if (mime.startsWith("image/")) return "fa fa-image mcp-chat-attachment-image";
        if (mime.startsWith("audio/")) return "fa fa-microphone mcp-chat-attachment-audio";
        if (mime.startsWith("video/")) return "fa fa-video-camera mcp-chat-attachment-video";
        if (mime === "application/pdf") return "fa fa-file-pdf-o mcp-chat-attachment-pdf";
        return "fa fa-file-o mcp-chat-attachment-document";
    }
}

// Registrar el componente como widget de campo
registry.category("fields").add("mcp_chat_widget", {
    component: McpChatWidget,
});
