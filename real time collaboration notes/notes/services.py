from .models import Note, NoteShare

def can_read(note: Note, user) -> bool:
    if not user.is_authenticated:
        return False
    if note.owner_id == user.id:
        return True
    return NoteShare.objects.filter(note=note, user=user).exists()

def can_write(note: Note, user) -> bool:
    if not user.is_authenticated:
        return False
    if note.owner_id == user.id:
        return True
    return NoteShare.objects.filter(
        note=note, user=user, permission=NoteShare.PERM_WRITE
    ).exists()