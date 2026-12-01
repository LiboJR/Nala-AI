import asyncio
import sys
sys.path.insert(0, r'e:\Mark-XXXIX-main\Mark-XXXIX-main')
from speech_queue import SerialSpeechQueue

async def main():
    sent = []
    async def fake_send(text: str) -> None:
        sent.append(text)
        await asyncio.sleep(0.001)

    q = SerialSpeechQueue()
    await q.start(fake_send)
    await q.enqueue('first')
    await q.enqueue('second')
    await q.close()
    print(sent)

asyncio.run(main())
