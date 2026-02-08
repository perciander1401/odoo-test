/** @odoo-module **/
/**
 * Media Capture Widget - Voice recording and camera capture for MCP Chat wizard
 * This widget provides buttons to record audio and take photos,
 * then creates ir.attachment records and adds them to the parent form.
 */

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, useRef, onMounted, onWillUnmount } from "@odoo/owl";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

export class MediaCaptureWidget extends Component {
    static template = "mcp_chat.MediaCaptureWidget";
    static props = { ...standardFieldProps };

    setup() {
        this.notification = useService("notification");
        this.orm = useService("orm");

        this.state = useState({
            isRecording: false,
            recordingTime: 0,
            showCamera: false,
        });

        this.rootRef = useRef("root");
        this.cameraVideoRef = useRef("cameraVideo");
        this.cameraCanvasRef = useRef("cameraCanvas");

        this._mediaRecorder = null;
        this._audioChunks = [];
        this._recordingTimer = null;
        this._cameraStream = null;

        this._onPaste = this._handlePaste.bind(this);

        onMounted(() => {
            // Listen for paste events on the closest dialog/form
            const el = this.rootRef.el;
            const form = el?.closest(".modal-content") || document;
            form.addEventListener("paste", this._onPaste);
            this._pasteTarget = form;
        });

        onWillUnmount(() => {
            this._stopRecordingCleanup();
            this._stopCameraStream();
            if (this._pasteTarget) {
                this._pasteTarget.removeEventListener("paste", this._onPaste);
            }
        });
    }

    // ==================== Clipboard Paste ====================

    _handlePaste(ev) {
        const items = ev.clipboardData?.items;
        if (!items) return;

        for (const item of items) {
            if (item.type.startsWith("image/")) {
                ev.preventDefault();
                const file = item.getAsFile();
                if (file) {
                    this._processClipboardImage(file);
                }
                return;
            }
        }
    }

    async _processClipboardImage(file) {
        const mimeType = file.type || "image/png";
        const ext = mimeType.includes("png") ? "png" : mimeType.includes("jpeg") ? "jpg" : "png";
        const fileName = `clipboard_${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "")}.${ext}`;

        const reader = new FileReader();
        reader.onload = async (e) => {
            const base64 = e.target.result.split(",")[1];
            await this._createAndAddAttachment(fileName, mimeType, base64);
        };
        reader.readAsDataURL(file);
    }

    // ==================== Voice Recording ====================

    async startRecording() {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            this._audioChunks = [];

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
                stream.getTracks().forEach((track) => track.stop());
            };

            this._mediaRecorder.start();
            this.state.isRecording = true;
            this.state.recordingTime = 0;

            this._recordingTimer = setInterval(() => {
                this.state.recordingTime++;
                if (this.state.recordingTime >= 120) {
                    this.stopRecording();
                }
            }, 1000);
        } catch (error) {
            console.error("Error accessing microphone:", error);
            this.notification.add(
                "No se pudo acceder al micrófono. Verifica los permisos.",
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
        const ext = mimeType.includes("webm") ? "webm" : mimeType.includes("ogg") ? "ogg" : "mp4";
        const fileName = `voice_${new Date().toISOString().slice(11, 19).replace(/:/g, "")}.${ext}`;

        const reader = new FileReader();
        reader.onload = async (e) => {
            const base64 = e.target.result.split(",")[1];
            await this._createAndAddAttachment(fileName, mimeType, base64);
        };
        reader.readAsDataURL(audioBlob);
    }

    // ==================== Camera Capture ====================

    async openCamera() {
        try {
            this.state.showCamera = true;

            await new Promise((resolve) => setTimeout(resolve, 150));

            const videoEl = this.cameraVideoRef.el;
            if (!videoEl) {
                this.notification.add("Elemento de cámara no encontrado", { type: "danger" });
                this.state.showCamera = false;
                return;
            }

            this._cameraStream = await navigator.mediaDevices.getUserMedia({
                video: { facingMode: "environment" },
                audio: false,
            });

            videoEl.srcObject = this._cameraStream;
        } catch (error) {
            console.error("Error accessing camera:", error);
            this.state.showCamera = false;
            this.notification.add(
                "No se pudo acceder a la cámara. Verifica los permisos.",
                { type: "warning" }
            );
        }
    }

    async capturePhoto() {
        const videoEl = this.cameraVideoRef.el;
        const canvasEl = this.cameraCanvasRef.el;

        if (!videoEl || !canvasEl) return;

        canvasEl.width = videoEl.videoWidth;
        canvasEl.height = videoEl.videoHeight;

        const ctx = canvasEl.getContext("2d");
        ctx.drawImage(videoEl, 0, 0);

        const dataUrl = canvasEl.toDataURL("image/jpeg", 0.85);
        const base64 = dataUrl.split(",")[1];

        const fileName = `photo_${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "")}.jpg`;

        this.closeCamera();
        await this._createAndAddAttachment(fileName, "image/jpeg", base64);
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

    // ==================== Attachment Creation ====================

    async _createAndAddAttachment(fileName, mimeType, base64Data) {
        try {
            // Create ir.attachment via ORM
            const attachmentId = await this.orm.create("ir.attachment", [{
                name: fileName,
                datas: base64Data,
                mimetype: mimeType,
                res_model: "mcp.chat.send.wizard",
                res_id: 0,
            }]);

            // Add to the current record's attachment_ids
            const attachField = this.props.record.data.attachment_ids;
            let currentIds = [];
            if (attachField) {
                if (attachField.currentIds) {
                    currentIds = attachField.currentIds.slice();
                } else if (attachField.resIds) {
                    currentIds = attachField.resIds.slice();
                } else if (Array.isArray(attachField.records)) {
                    currentIds = attachField.records.map(r => r.resId);
                }
            }
            currentIds.push(attachmentId[0]);

            // Update the field
            await this.props.record.update({
                attachment_ids: [
                    [6, 0, currentIds],
                ],
            });

            this.notification.add(
                `${fileName} adjuntado correctamente`,
                { type: "success", sticky: false }
            );
        } catch (error) {
            console.error("Error creating attachment:", error);
            this.notification.add(
                `Error al adjuntar ${fileName}: ${error.message}`,
                { type: "danger" }
            );
        }
    }
}

registry.category("fields").add("media_capture", {
    component: MediaCaptureWidget,
    supportedTypes: ["char"],
});
