import hashlib
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet
from fastapi import HTTPException

root = Path("data")
root.mkdir(mode=0o700, exist_ok=True)


def private(name, value):
    path = root / name
    if not path.exists():
        with open(path, "xb") as f:
            path.chmod(0o600)
            f.write(value)
    return path.read_bytes()


cipher = Fernet(private("key", Fernet.generate_key()))


def seal(value):
    return cipher.encrypt(value.encode())


def reveal(value):
    return cipher.decrypt(value).decode()


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def token():
    return secrets.token_urlsafe(32)


def check(condition, message="Access denied", status=403):
    if not condition:
        raise HTTPException(status, message)


@contextmanager
def db():
    c = sqlite3.connect(root / "desk.db", timeout=10)
    c.row_factory = sqlite3.Row
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            yield c
    finally:
        c.close()


with db() as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY, name TEXT UNIQUE, admin INTEGER, welcome INTEGER DEFAULT 1,
      password TEXT, invite TEXT UNIQUE, expires REAL, google BLOB, state TEXT, until REAL);
    CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, uid INTEGER, expires REAL);
    CREATE TABLE IF NOT EXISTS providers(
      id INTEGER PRIMARY KEY, name TEXT UNIQUE, kind TEXT, url TEXT, secret BLOB);
    CREATE TABLE IF NOT EXISTS models(
      id INTEGER PRIMARY KEY, pid INTEGER, model TEXT, input INTEGER, output INTEGER, UNIQUE(pid,model));
    CREATE TABLE IF NOT EXISTS limits_by_user(
      uid INTEGER, pid INTEGER, cap INTEGER, calls INTEGER, spent INTEGER DEFAULT 0,
      used INTEGER DEFAULT 0, PRIMARY KEY(uid,pid));
    CREATE TABLE IF NOT EXISTS billing(
      uid INTEGER, pid INTEGER, secret BLOB, mode TEXT, pending INTEGER DEFAULT 0, PRIMARY KEY(uid,pid));
    CREATE TABLE IF NOT EXISTS access(uid INTEGER, mid INTEGER, PRIMARY KEY(uid,mid));
    CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, client TEXT, secret BLOB);
    CREATE TABLE IF NOT EXISTS jobs(
      id INTEGER PRIMARY KEY, uid INTEGER, title TEXT, prompt TEXT, file BLOB, ext TEXT,
      classroom TEXT, status TEXT, answer TEXT, created REAL, UNIQUE(uid,classroom));
    CREATE TABLE IF NOT EXISTS fonts(
      uid INTEGER, hash TEXT, name TEXT, data BLOB, PRIMARY KEY(uid,hash));
    CREATE TABLE IF NOT EXISTS papers(job INTEGER PRIMARY KEY, uid INTEGER, pdf BLOB);
    CREATE TABLE IF NOT EXISTS events(uid INTEGER, job INTEGER, message TEXT, created REAL);
    """)
