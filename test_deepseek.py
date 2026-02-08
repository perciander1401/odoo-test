#!/usr/bin/env python3
"""
Test script for DeepSeek API integration
"""
import os
from openai import OpenAI

# Get API key from environment
api_key = os.environ.get('DEEPSEEK_API_KEY')
if not api_key:
    print("ERROR: DEEPSEEK_API_KEY not set in environment")
    exit(1)

# Initialize DeepSeek client
client = OpenAI(
    api_key=api_key,
    base_url="https://api.deepseek.com"
)

print("Testing DeepSeek API connection...")
print(f"Using model: deepseek-reasoner")

# Test 1: Simple chat completion
print("\n=== Test 1: Simple Chat ===")
try:
    response = client.chat.completions.create(
        model="deepseek-reasoner",
        messages=[
            {"role": "user", "content": "Responde solo: OK"}
        ]
    )
    print(f"✓ Success: {response.choices[0].message.content}")
except Exception as e:
    print(f"✗ Error: {e}")

# Test 2: Function calling
print("\n=== Test 2: Function Calling ===")
tools = [
    {
        "type": "function",
        "function": {
            "name": "calculate_sum",
            "description": "Calculate the sum of two numbers",
            "parameters": {
                "type": "object",
                "properties": {
                    "a": {"type": "number", "description": "First number"},
                    "b": {"type": "number", "description": "Second number"}
                },
                "required": ["a", "b"]
            }
        }
    }
]

try:
    response = client.chat.completions.create(
        model="deepseek-chat",  # Using chat model for function calling
        messages=[
            {"role": "user", "content": "Calcula la suma de 15 y 27"}
        ],
        tools=tools,
        tool_choice="auto"
    )

    message = response.choices[0].message

    if message.tool_calls:
        print(f"✓ Function called: {message.tool_calls[0].function.name}")
        print(f"  Arguments: {message.tool_calls[0].function.arguments}")
    else:
        print(f"✓ Response: {message.content}")

except Exception as e:
    print(f"✗ Error: {e}")

print("\n=== All tests completed ===")
