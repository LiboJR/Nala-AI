import asyncio
import sys
sys.path.insert(0, r'e:\Mark-XXXIX-main\Mark-XXXIX-main')
from speech_queue import SerialSpeechQueue

sent = []

async def fake_send(text):
    sent.append(text)
    await asyncio.sleep(0.001)

async def main():
    q = SerialSpeechQueue()
    await q.start(fake_send)
    await q.enqueue('first')
    await q.enqueue('second')
    await q.close()

asyncio.run(main())
print(sent)
