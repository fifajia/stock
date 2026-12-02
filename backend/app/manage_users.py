"""通过命令行维护平台用户，不提供公开注册入口。"""
import argparse
from getpass import getpass

from app.core.auth import hash_password, validate_username
from app.db.connection import get_connection


def main() -> None:
    parser = argparse.ArgumentParser(description="平台用户维护")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("create", "password", "role", "disable", "enable"):
        subparser = commands.add_parser(command)
        subparser.add_argument("username", type=validate_username)
        if command in {"create", "role"}:
            subparser.add_argument("--role", required=True, choices=("reader", "operator"))
    args = parser.parse_args()
    password_hash = None
    if args.command in {"create", "password"}:
        password = getpass("密码（8–20 位）：")
        if password != getpass("确认密码："):
            parser.error("两次密码不一致")
        try:
            password_hash = hash_password(password)
        except ValueError as exc:
            parser.error(str(exc))
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id FROM user_account WHERE username = %s FOR UPDATE", (args.username,))
            user = cursor.fetchone()
            if args.command == "create":
                if user:
                    parser.error("用户已存在")
                cursor.execute(
                    "INSERT INTO user_account (username, password_hash, role) VALUES (%s, %s, %s)",
                    (args.username, password_hash, args.role),
                )
            else:
                if not user:
                    parser.error("用户不存在")
                if args.command == "password":
                    cursor.execute("UPDATE user_account SET password_hash = %s, failed_attempts = 0, locked_until = NULL WHERE id = %s", (password_hash, user["id"]))
                elif args.command == "role":
                    cursor.execute("UPDATE user_account SET role = %s WHERE id = %s", (args.role, user["id"]))
                else:
                    cursor.execute("UPDATE user_account SET enabled = %s, failed_attempts = 0, locked_until = NULL WHERE id = %s", (int(args.command == "enable"), user["id"]))
                cursor.execute("DELETE FROM user_session WHERE user_id = %s", (user["id"],))
        conn.commit()
    finally:
        conn.close()
    print("用户操作完成")


if __name__ == "__main__":
    main()
