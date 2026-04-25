from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.models import User

from .models import Note, NoteShare
from .services import can_read, can_write

@login_required
def dashboard(request):
    owned = Note.objects.filter(owner=request.user)
    shared_ids = NoteShare.objects.filter(user=request.user).values_list("note_id", flat=True)
    shared = Note.objects.filter(id__in=shared_ids).exclude(owner=request.user)

    # titles are encrypted -> decrypted client-side on the page
    return render(request, "notes/dashboard.html", {
        "owned": owned,
        "shared": shared,
    })

@login_required
def create_note(request):
    """
    Client must POST enc_title + enc_content (ciphertext hex or base64).
    """
    if request.method == "POST":
        enc_title_hex = request.POST.get("enc_title_hex", "")
        enc_content_hex = request.POST.get("enc_content_hex", "")

        if not enc_title_hex or not enc_content_hex:
            messages.error(request, "Missing encrypted fields.")
            return redirect("dashboard")

        note = Note.objects.create(
            owner=request.user,
            enc_title=bytes.fromhex(enc_title_hex),
            enc_content=bytes.fromhex(enc_content_hex),
        )
        return redirect("note_editor", note_id=note.id)

    return render(request, "notes/create_note.html")

@login_required
def note_editor(request, note_id):
    note = get_object_or_404(Note, id=note_id)
    if not can_read(note, request.user):
        messages.error(request, "No access.")
        return redirect("dashboard")

    return render(request, "notes/editor.html", {
        "note": note,
        "can_write": can_write(note, request.user),
        "enc_title_hex": note.enc_title.hex(),
        "enc_content_hex": note.enc_content.hex(),
    })

@login_required
def share_settings(request, note_id):
    note = get_object_or_404(Note, id=note_id)
    if note.owner_id != request.user.id:
        messages.error(request, "Only the owner can manage sharing.")
        return redirect("note_editor", note_id=note.id)

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        perm = request.POST.get("perm", NoteShare.PERM_READ)

        target = User.objects.filter(username=username).first()
        if not target:
            messages.error(request, "User not found.")
            return redirect("share_settings", note_id=note.id)

        if target.id == request.user.id:
            messages.error(request, "You already own this note.")
            return redirect("share_settings", note_id=note.id)

        NoteShare.objects.update_or_create(
            note=note, user=target,
            defaults={"permission": perm}
        )
        messages.success(request, "Access updated.")
        return redirect("share_settings", note_id=note.id)

    shares = NoteShare.objects.filter(note=note).select_related("user")
    return render(request, "notes/share.html", {"note": note, "shares": shares})

# Optional stubs
@login_required
def versions(request, note_id):
    return render(request, "notes/versions.html")

@login_required
def activity(request, note_id):
    return render(request, "notes/activity.html")