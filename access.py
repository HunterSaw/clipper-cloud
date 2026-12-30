"""Access policy shared by the UI and all protected database operations."""
from accounts import db


def require_access(url, name, *, admin=False):
    with db(url) as c:
        return check_access(c, name, admin=admin)


def check_access(c, name, *, admin=False):
    row = c.execute("""SELECT a.blocked, t.uid,
        EXISTS(SELECT 1 FROM studio_owners o WHERE o.uname=a.username)
        FROM clipper_accounts a LEFT JOIN tg_verified t ON t.username=a.username
        WHERE a.username=%s""", (name,)).fetchone()
    if not row or row[0] or not row[1]:
        raise ValueError("Доступ закрыт: войдите и подтвердите привязку Telegram. Заблокированные аккаунты не допускаются.")
    if admin and not row[2]:
        raise ValueError("Недостаточно прав администратора.")
    return row[1]
