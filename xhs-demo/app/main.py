from flask import Blueprint, render_template, redirect, url_for, flash, session, request
from functools import wraps
import pymysql
from .db import get_conn

bp = Blueprint("main", __name__)

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("uid"):
            flash("请先登录。", "error")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped

@bp.route("/", methods=["GET"])
def home():
    # 直接进广场
    return redirect(url_for("main.feed"))

# —— 广场（所有人的帖子）——
@bp.route("/feed", methods=["GET"])
def feed():
    posts, comments_map = [], {}
    try:
        with get_conn().cursor(pymysql.cursors.DictCursor) as cur:
            # 取最新 50 条帖子 + 作者（补上 p.user_id）
            cur.execute("""
                SELECT p.id, p.user_id, p.content, p.created_at,
                       u.username, u.nickname
                FROM posts p
                JOIN users u ON u.id = p.user_id
                ORDER BY p.created_at DESC
                LIMIT 50
            """)
            posts = cur.fetchall()

            if posts:
                post_ids = tuple(p["id"] for p in posts)
                if len(post_ids) == 1:
                    in_clause = f"({post_ids[0]})"
                else:
                    in_clause = str(post_ids)
                # 取评论（补上 c.user_id）
                cur.execute(f"""
                    SELECT c.id, c.post_id, c.user_id, c.content, c.created_at,
                           u.username, u.nickname
                    FROM comments c
                    JOIN users u ON u.id = c.user_id
                    WHERE c.post_id IN {in_clause}
                    ORDER BY c.created_at ASC
                """)
                comments = cur.fetchall()
                for c in comments:
                    comments_map.setdefault(c["post_id"], []).append(c)
    except Exception as e:
        flash(f"读取广场失败：{e}", "error")

    return render_template(
        "feed.html",
        posts=posts,
        comments_map=comments_map,
        is_logged_in=bool(session.get("uid"))
    )

# —— 发表评论（需登录）——
@bp.route("/comment/<int:post_id>", methods=["POST"])
@login_required
def comment(post_id: int):
    content = (request.form.get("content") or "").strip()
    if not content:
        flash("评论不能为空。", "error")
        return redirect(url_for("main.feed") + f"#post-{post_id}")
    if len(content) > 1000:
        flash("评论过长（最多1000字）。", "error")
        return redirect(url_for("main.feed") + f"#post-{post_id}")

    try:
        with get_conn().cursor() as cur:
            cur.execute(
                "INSERT INTO comments (post_id, user_id, content) VALUES (%s,%s,%s)",
                (post_id, session["uid"], content)
            )
        flash("评论已发布。", "success")
    except Exception as e:
        flash(f"发布评论失败：{e}", "error")
    return redirect(url_for("main.feed") + f"#post-{post_id}")

# —— 用户公开主页 ——
@bp.route("/user/<int:user_id>", methods=["GET"])
def user_posts(user_id: int):
    profile = None
    posts = []
    try:
        with get_conn().cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT id, username, nickname FROM users WHERE id=%s LIMIT 1", (user_id,))
            profile = cur.fetchone()
            if not profile:
                flash("该用户不存在。", "error")
                return redirect(url_for("main.feed"))
            cur.execute("""
                SELECT id, content, created_at
                FROM posts
                WHERE user_id=%s
                ORDER BY created_at DESC
                LIMIT 100
            """, (user_id,))
            posts = cur.fetchall()
    except Exception as e:
        flash(f"读取用户主页失败：{e}", "error")
        return redirect(url_for("main.feed"))

    return render_template(
        "user.html",
        profile=profile,
        posts=posts,
        current_uid=session.get("uid")
    )

@bp.route("/me", methods=["GET"])
@login_required
def me():
    display = session.get("nickname") or session.get("username")
    posts = []
    try:
        with get_conn().cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("""
                SELECT id, content, created_at
                FROM posts
                WHERE user_id=%s
                ORDER BY created_at DESC
                LIMIT 100
            """, (session.get("uid"),))
            posts = cur.fetchall()
    except Exception as e:
        flash(f"读取帖子失败：{e}", "error")

    return render_template(
        "me.html",
        display_name=display,
        username=session.get("username"),
        nickname=session.get("nickname"),
        posts=posts,
        uid=session.get("uid")   # 方便 me.html 加“查看我的公开主页”链接
    )

@bp.route("/post", methods=["POST"])
@login_required
def create_post():
    content = (request.form.get("content") or "").strip()
    if not content:
        flash("内容不能为空。", "error")
        return redirect(url_for("main.me"))
    if len(content) > 2000:
        flash("内容过长（最多2000字）。", "error")
        return redirect(url_for("main.me"))

    try:
        with get_conn().cursor() as cur:
            cur.execute("INSERT INTO posts (user_id, content) VALUES (%s,%s)", (session["uid"], content))
        flash("发布成功！", "success")
    except Exception as e:
        flash(f"发布失败：{e}", "error")
    return redirect(url_for("main.me"))

@bp.route("/post/<int:post_id>/delete", methods=["POST"])
@login_required
def delete_post(post_id: int):
    try:
        with get_conn().cursor() as cur:
            cur.execute("DELETE FROM posts WHERE id=%s AND user_id=%s", (post_id, session["uid"]))
            if cur.rowcount:
                flash("已删除。", "success")
            else:
                flash("删除失败：不存在或无权限。", "error")
    except Exception as e:
        flash(f"删除失败：{e}", "error")
    return redirect(url_for("main.me"))
