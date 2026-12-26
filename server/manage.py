"""Quản lý tài khoản nhân viên từ dòng lệnh.

  python manage.py create-user an --name "Nguyễn Văn An" [--admin] [--password xxx]
  python manage.py set-password an
  python manage.py rename an --name "Tên mới"
  python manage.py disable an | enable an
  python manage.py list-users
  python manage.py report [--from 2026-12-01] [--to 2026-12-31]
"""

import argparse
import getpass
import sys
from datetime import date

from sqlalchemy import select

import service
from db import AuthToken, SessionLocal, User, init_db, utcnow
from security import hash_password


def _ask_password(given):
    if given:
        return given
    pw = getpass.getpass("Mật khẩu: ")
    if pw != getpass.getpass("Nhập lại: "):
        sys.exit("Mật khẩu không khớp")
    if len(pw) < 6:
        sys.exit("Mật khẩu tối thiểu 6 ký tự")
    return pw


def _get_user(db, username):
    u = db.scalar(select(User).where(User.username == username.lower()))
    if not u:
        sys.exit(f"Không tìm thấy tài khoản '{username}'")
    return u


def main():
    p = argparse.ArgumentParser(description="Quản lý WorkSession")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("create-user")
    c.add_argument("username")
    c.add_argument("--name", required=True, help="Họ tên hiển thị")
    c.add_argument("--admin", action="store_true")
    c.add_argument("--password")

    sp = sub.add_parser("set-password")
    sp.add_argument("username")
    sp.add_argument("--password")

    rn = sub.add_parser("rename", help="Đổi họ tên hiển thị")
    rn.add_argument("username")
    rn.add_argument("--name", required=True)

    for name in ("disable", "enable"):
        sub.add_parser(name).add_argument("username")

    sub.add_parser("list-users")

    r = sub.add_parser("report")
    r.add_argument("--from", dest="d_from", type=date.fromisoformat)
    r.add_argument("--to", dest="d_to", type=date.fromisoformat)

    args = p.parse_args()
    init_db()

    with SessionLocal() as db:
        if args.cmd == "create-user":
            username = args.username.strip().lower()
            if db.scalar(select(User).where(User.username == username)):
                sys.exit(f"Tài khoản '{username}' đã tồn tại")
            db.add(User(username=username, full_name=args.name, is_admin=args.admin,
                        password_hash=hash_password(_ask_password(args.password))))
            db.commit()
            print(f"Đã tạo tài khoản {username}{' (admin)' if args.admin else ''}")

        elif args.cmd == "set-password":
            u = _get_user(db, args.username)
            u.password_hash = hash_password(_ask_password(args.password))
            db.query(AuthToken).filter(AuthToken.user_id == u.id).delete()  # buộc đăng nhập lại
            db.commit()
            print("Đã đổi mật khẩu")

        elif args.cmd == "rename":
            u = _get_user(db, args.username)
            old = u.full_name
            u.full_name = args.name.strip()
            db.commit()
            print(f"Đã đổi tên {u.username}: {old} -> {u.full_name}")

        elif args.cmd in ("disable", "enable"):
            u = _get_user(db, args.username)
            u.is_active = args.cmd == "enable"
            if not u.is_active:
                db.query(AuthToken).filter(AuthToken.user_id == u.id).delete()
            db.commit()
            print(f"Đã {'mở khóa' if u.is_active else 'khóa'} {u.username}")

        elif args.cmd == "list-users":
            for u in db.scalars(select(User).order_by(User.username)):
                flags = ("admin " if u.is_admin else "") + ("" if u.is_active else "KHÓA")
                print(f"{u.username:<20} {u.full_name:<30} {flags}")

        elif args.cmd == "report":
            today = service.today_local(utcnow())
            d_from = args.d_from or today.replace(day=1)
            d_to = args.d_to or today
            print(f"Báo cáo {d_from} -> {d_to}")
            for row in service.report(db, d_from, d_to, utcnow()):
                print(f"{row['full_name']:<30} {row['total_seconds'] / 3600:>7.2f} giờ  {row['sessions']:>3} phiên")


if __name__ == "__main__":
    main()
