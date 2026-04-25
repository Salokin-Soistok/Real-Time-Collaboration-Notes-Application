import json
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from notes.models import Note, EncryptedDelta
from notes.services import can_read, can_write

@database_sync_to_async
def get_note(note_id):
    return Note.objects.get(id=note_id)

@database_sync_to_async
def user_can_read(note, user):
    return can_read(note, user)

@database_sync_to_async
def user_can_write(note, user):
    return can_write(note, user)

@database_sync_to_async
def next_seq(note):
    last = EncryptedDelta.objects.filter(note=note).order_by("-seq").first()
    return (last.seq + 1) if last else 1

@database_sync_to_async
def store_delta(note, user, payload_bytes, seq, client_msg_id):
    # unique_together(note, client_msg_id) gives dedupe
    return EncryptedDelta.objects.create(
        note=note,
        sender=user,
        payload=payload_bytes,
        seq=seq,
        client_msg_id=client_msg_id,
    )

@database_sync_to_async
def fetch_deltas_since(note, after_seq):
    qs = EncryptedDelta.objects.filter(note=note, seq__gt=after_seq).order_by("seq")
    return [(d.seq, d.client_msg_id, bytes(d.payload), d.sender_id) for d in qs]


class NoteConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        user = self.scope["user"]
        if not user.is_authenticated:
            await self.close(code=4401)  # Unauthorized
            return

        self.note_id = self.scope["url_route"]["kwargs"]["note_id"]
        self.room_name = f"note_{self.note_id}"

        try:
            self.note = await get_note(self.note_id)
        except Note.DoesNotExist:
            await self.close(code=4404)
            return

        if not await user_can_read(self.note, user):
            await self.close(code=4403)  # Forbidden
            return

        await self.channel_layer.group_add(self.room_name, self.channel_name)
        await self.accept()

        # Optional: presence announce
        await self.channel_layer.group_send(
            self.room_name,
            {
                "type": "presence",
                "event": "join",
                "user_id": user.id,
            }
        )

    async def disconnect(self, code):
        if hasattr(self, "room_name"):
            user = self.scope["user"]
            await self.channel_layer.group_discard(self.room_name, self.channel_name)
            await self.channel_layer.group_send(
                self.room_name,
                {
                    "type": "presence",
                    "event": "leave",
                    "user_id": user.id,
                }
            )

    async def receive(self, text_data=None, bytes_data=None):
        """
        Message types (JSON):
        - {type:"delta", client_msg_id:"...", after_seq:<int>, payload_b64:"..."}
        - {type:"sync", after_seq:<int>}
        - {type:"typing", is_typing:true/false}
        """
        user = self.scope["user"]
        data = json.loads(text_data)

        msg_type = data.get("type")

        if msg_type == "sync":
            after_seq = int(data.get("after_seq", 0))
            deltas = await fetch_deltas_since(self.note, after_seq)
            await self.send(text_data=json.dumps({
                "type": "sync_result",
                "deltas": [
                    {"seq": seq, "client_msg_id": cmid, "payload_b64": payload.hex(), "sender_id": sender_id}
                    for (seq, cmid, payload, sender_id) in deltas
                ]
            }))
            return

        if msg_type == "typing":
            # ephemeral presence (not stored)
            await self.channel_layer.group_send(
                self.room_name,
                {
                    "type": "typing",
                    "user_id": user.id,
                    "is_typing": bool(data.get("is_typing")),
                }
            )
            return

        if msg_type == "delta":
            if not await user_can_write(self.note, user):
                await self.send(text_data=json.dumps({"type": "error", "error": "no_write_permission"}))
                return

            client_msg_id = data.get("client_msg_id")
            if not client_msg_id:
                await self.send(text_data=json.dumps({"type": "error", "error": "missing_client_msg_id"}))
                return

            # Opaque encrypted payload (we never decrypt)
            # NOTE: using hex here for simplicity; switch to base64 later if you want
            payload_hex = data.get("payload_hex")
            if not payload_hex:
                await self.send(text_data=json.dumps({"type": "error", "error": "missing_payload"}))
                return

            payload_bytes = bytes.fromhex(payload_hex)
            seq = await next_seq(self.note)

            try:
                await store_delta(self.note, user, payload_bytes, seq, client_msg_id)
            except Exception:
                # likely duplicate client_msg_id
                await self.send(text_data=json.dumps({"type": "ack", "client_msg_id": client_msg_id, "status": "duplicate"}))
                return

            # Relay to all clients
            await self.channel_layer.group_send(
                self.room_name,
                {
                    "type": "delta_broadcast",
                    "seq": seq,
                    "client_msg_id": client_msg_id,
                    "payload_hex": payload_hex,
                    "sender_id": user.id,
                }
            )

            await self.send(text_data=json.dumps({"type": "ack", "client_msg_id": client_msg_id, "status": "ok", "seq": seq}))

    async def delta_broadcast(self, event):
        await self.send(text_data=json.dumps({
            "type": "delta",
            "seq": event["seq"],
            "client_msg_id": event["client_msg_id"],
            "payload_hex": event["payload_hex"],
            "sender_id": event["sender_id"],
        }))

    async def presence(self, event):
        await self.send(text_data=json.dumps({
            "type": "presence",
            "event": event["event"],
            "user_id": event["user_id"],
        }))

    async def typing(self, event):
        await self.send(text_data=json.dumps({
            "type": "typing",
            "user_id": event["user_id"],
            "is_typing": event["is_typing"],
        }))
