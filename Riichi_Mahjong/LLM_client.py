import requests

class LocalLLM:
    def __init__(self):
        self.url = "http://localhost:11434/api/chat"

    def chat(self, messages, model="llama3.2:3b"):
        response = requests.post(
            self.url,
            json={
                "model": model,
                "messages": messages,
                "stream": False
            },
        )
        data = response.json()

        return data["message"]["content"]
    
if __name__ == "__main__":
    llm = LocalLLM()
    messages = [
        {"role": "user", "content": "Hello"}
    ]
    response = llm.chat(messages)
    print(f"Response: {response}")