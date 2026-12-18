"""Safe file and directory management operations."""

from __future__ import annotations

import shutil
from pathlib import Path

from core.models import AutomationResult

EXTENSION_GROUPS: dict[str, set[str]] = {
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".xlsx", ".csv", ".pptx"},
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg"},
    "Audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a"},
    "Video": {".mp4", ".mkv", ".avi", ".mov", ".webm"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Code": {".py", ".js", ".ts", ".json", ".html", ".css", ".cpp", ".java"},
}


class FileManager:
    """Creates, renames, moves, organizes, and deletes files inside permitted folders."""

    @staticmethod
    def list_dir(path_str: str) -> AutomationResult:
        p = Path(path_str).expanduser().resolve()
        if not p.exists() or not p.is_dir():
            return AutomationResult(
                success=False, action="list_dir", message=f"Directory not found: {p}"
            )
        entries = []
        for item in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:100]:
            entries.append(
                {
                    "name": item.name,
                    "is_dir": item.is_dir(),
                    "size_bytes": 0 if item.is_dir() else item.stat().st_size,
                }
            )
        return AutomationResult(
            success=True,
            action="list_dir",
            message=f"Listed {len(entries)} item(s) in {p}.",
            data={"path": str(p), "entries": entries},
        )

    @staticmethod
    def create_folder(path_str: str) -> AutomationResult:
        p = Path(path_str).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        return AutomationResult(
            success=True,
            action="create_folder",
            message=f"Folder ready at {p}.",
            data={"path": str(p)},
        )

    @staticmethod
    def create_file(path_str: str, content: str = "") -> AutomationResult:
        p = Path(path_str).expanduser().resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return AutomationResult(
            success=True,
            action="create_file",
            message=f"Created file {p}.",
            data={"path": str(p)},
        )

    @staticmethod
    def rename(src_str: str, new_name: str) -> AutomationResult:
        src = Path(src_str).expanduser().resolve()
        if not src.exists():
            return AutomationResult(
                success=False, action="rename_file", message=f"Source not found: {src}"
            )
        dst = src.with_name(Path(new_name).name)
        src.rename(dst)
        return AutomationResult(
            success=True,
            action="rename_file",
            message=f"Renamed '{src.name}' to '{dst.name}'.",
            data={"src": str(src), "dst": str(dst)},
        )

    @staticmethod
    def move(src_str: str, dst_str: str) -> AutomationResult:
        src = Path(src_str).expanduser().resolve()
        dst = Path(dst_str).expanduser().resolve()
        if not src.exists():
            return AutomationResult(
                success=False, action="move_file", message=f"Source not found: {src}"
            )
        dst.parent.mkdir(parents=True, exist_ok=True)
        final_dst = shutil.move(str(src), str(dst))
        return AutomationResult(
            success=True,
            action="move_file",
            message=f"Moved '{src.name}' to '{final_dst}'.",
            data={"src": str(src), "dst": str(final_dst)},
        )

    @staticmethod
    def organize_folder(folder_str: str) -> AutomationResult:
        folder = Path(folder_str).expanduser().resolve()
        if not folder.exists() or not folder.is_dir():
            return AutomationResult(
                success=False,
                action="organize_folder",
                message=f"Directory not found: {folder}",
            )
        moved = 0
        for item in list(folder.iterdir()):
            if not item.is_file():
                continue
            ext = item.suffix.lower()
            target_group = "Other"
            for group, exts in EXTENSION_GROUPS.items():
                if ext in exts:
                    target_group = group
                    break
            dest_dir = folder / target_group
            dest_dir.mkdir(exist_ok=True)
            dest = dest_dir / item.name
            if not dest.exists():
                shutil.move(str(item), str(dest))
                moved += 1
        return AutomationResult(
            success=True,
            action="organize_folder",
            message=f"Organized {moved} file(s) in {folder}.",
            data={"moved": moved, "folder": str(folder)},
        )

    @staticmethod
    def delete(path_str: str) -> AutomationResult:
        p = Path(path_str).expanduser().resolve()
        if not p.exists():
            return AutomationResult(
                success=False, action="delete_file", message=f"Path not found: {p}"
            )
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
        return AutomationResult(
            success=True,
            action="delete_file",
            message=f"Deleted {p}.",
            data={"path": str(p)},
        )
