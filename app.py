"""
app.py — Chainlit UI (Phân hệ 3).

Chạy (sau khi backend đã chạy ở port 8000):
    chainlit run app.py -w --port 8080

Luồng:
  1. Người dùng gõ câu hỏi.
  2. Gọi POST /ask (SSE) -> stream token real-time vào khung chat.
  3. Nhận event citations -> fetch /document/{parent_id} -> tạo Source Tag.
  4. Click vào tên nguồn trong câu trả lời -> mở toàn văn điều luật ở panel bên phải
     (Chainlit side view — thay cho split-screen).
"""
import json
import os

import chainlit as cl
import httpx

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")


@cl.on_chat_start
async def on_start():
    await cl.Message(
        content=(
            "Xin chào! Tôi là trợ lý tra cứu pháp luật (bản demo Phân hệ 3).\n\n"
            "Thử hỏi: *\"Tôi muốn nghỉ việc thì phải báo trước bao nhiêu ngày?\"*, "
            "*\"Lãi suất cho vay tối đa là bao nhiêu?\"*, "
            "*\"Ly hôn thì chia tài sản thế nào?\"*"
        )
    ).send()


async def _fetch_document(client: httpx.AsyncClient, parent_id: str) -> dict | None:
    try:
        resp = await client.get(f"{BACKEND_URL}/document/{parent_id}", timeout=10)
        if resp.status_code == 200:
            return resp.json()
    except httpx.HTTPError:
        pass
    return None


@cl.on_message
async def on_message(message: cl.Message):
    msg = cl.Message(content="")
    await msg.send()

    citations: list[dict] = []

    try:
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream(
                "POST",
                f"{BACKEND_URL}/ask",
                json={"question": message.content},
            ) as resp:
                if resp.status_code != 200:
                    await resp.aread()
                    msg.content = f"Lỗi backend (HTTP {resp.status_code}). Kiểm tra lại server."
                    await msg.update()
                    return

                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[len("data: "):])

                    if event["type"] == "token":
                        await msg.stream_token(event["content"])
                    elif event["type"] == "citations":
                        citations = event["items"]
                    elif event["type"] == "done":
                        break

            # Render Source Tags + side view toàn văn
            if citations:
                elements = []
                source_lines = ["\n\n---\n**Nguồn trích dẫn** *(nhấn để xem toàn văn)*:"]
                for c in citations:
                    doc = await _fetch_document(client, c["parent_id"])
                    if doc is None:
                        source_lines.append(f'- {c["tag"]} *(không tải được toàn văn)*')
                        continue
                    side_text = (
                        f'# {doc["article_no"]}. {doc["article_title"]}\n\n'
                        f'**{doc["law_name"]}** — Số {doc["law_no"]}\n\n'
                        f'*Ban hành: {doc["issued_date"]} — Hiệu lực: {doc["effective_date"]}*\n\n'
                        f'---\n\n{doc["full_text"]}'
                    )
                    # Tên element xuất hiện trong nội dung -> Chainlit tự biến thành
                    # link mở side panel
                    elements.append(
                        cl.Text(name=c["tag"], content=side_text, display="side")
                    )
                    source_lines.append(f'- {c["tag"]} (độ liên quan: {c["score"]})')

                msg.elements = elements
                await msg.stream_token("\n".join(source_lines))

        await msg.update()

    except httpx.ConnectError:
        msg.content = (
            f"Không kết nối được backend tại `{BACKEND_URL}`.\n\n"
            "Hãy chạy backend trước: `uvicorn main:app --reload --port 8000`"
        )
        await msg.update()
