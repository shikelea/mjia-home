"""Widgets persistence boundary: report failure before committing UI state."""


def persist(parent, save, *args, **kwargs) -> bool:
    try:
        save(*args, **kwargs)
    except OSError as error:
        from app.ui.toast import Toast
        Toast.info(parent, f"保存失败：{error}", 4000)
        return False
    return True
