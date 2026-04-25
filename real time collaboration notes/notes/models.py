import uuid
from django.db import models
from django.contrib.auth.models import User

class Note(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="owned_notes")

    # Zero-knowledge: server stores only ciphertext
    enc_title = models.BinaryField()
    enc_content = models.BinaryField()

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Note({self.id}) owner={self.owner_id}"


class NoteShare(models.Model):
    PERM_READ = "READ"
    PERM_WRITE = "WRITE"
    PERMS = [(PERM_READ, "Read"), (PERM_WRITE, "Write")]

    note = models.ForeignKey(Note, on_delete=models.CASCADE, related_name="shares")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="shared_notes")
    permission = models.CharField(max_length=8, choices=PERMS, default=PERM_READ)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("note", "user")


class EncryptedDelta(models.Model):
    """
    Operational Sync (preferred):
    - server stores encrypted deltas (opaque bytes)
    - used to replay state for late joiners or lost messages
    """
    note = models.ForeignKey(Note, on_delete=models.CASCADE, related_name="deltas")
    sender = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    # bytes for ciphertext delta package (nonce + ciphertext + tag etc.)
    payload = models.BinaryField()

    # ordering + idempotency
    seq = models.BigIntegerField()  # monotonic per note
    client_msg_id = models.CharField(max_length=64)  # for dedupe

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["note", "seq"]),
            models.Index(fields=["note", "client_msg_id"]),
        ]
        unique_together = ("note", "client_msg_id")
