#!/usr/bin/env python3
"""Collecteur d'audit VPS — parse auth.log, wtmp, auditd et .bash_history.

Tourne dans un conteneur python:3.12-alpine avec la racine hôte montée
en lecture seule sur $HOST_ROOT (défaut /host) et un volume writable
$DB_DIR contenant audit.db (défaut /data/audit.db).

Aucune dépendance externe : stdlib uniquement.
"""

import gzip
import hashlib
import ipaddress
import json
import os
import re
import sqlite3
import struct
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

HOST_ROOT = os.environ.get('HOST_ROOT', '/host').rstrip('/')
DB_PATH = os.environ.get('DB_PATH', '/data/audit.db')
INTERVAL = int(os.environ.get('COLLECT_INTERVAL', '60'))
GEOIP_ENABLED = os.environ.get('GEOIP_ENABLED', '1') == '1'
GEOIP_URL = os.environ.get('GEOIP_URL', 'http://ip-api.com/batch')
DB_UID = int(os.environ.get('DB_UID', '0'))
DB_GID = int(os.environ.get('DB_GID', '33'))  # www-data : lecture depuis Gunicorn

# Firewall : ipset appliqué via iptables en tête de la chaîne INPUT de l'hôte
IPSET = os.environ.get('BAN_IPSET', 'vps_audit_block')
IPSET_ALLOW = os.environ.get('ALLOW_IPSET', 'vps_audit_allow')
BANS_ENABLED = os.environ.get('BANS_ENABLED', '1') == '1'
AUTOBAN_ENABLED = os.environ.get('AUTOBAN_ENABLED', '1') == '1'
AUTOBAN_THRESHOLD = int(os.environ.get('AUTOBAN_THRESHOLD', '5'))
AUTOBAN_WINDOW_MIN = int(os.environ.get('AUTOBAN_WINDOW_MIN', '10'))
BLOCKLIST_INTERVAL = int(os.environ.get('BLOCKLIST_INTERVAL', str(6 * 3600)))
BLOCKLISTS = {
    'blocklist.de-ssh': 'https://lists.blocklist.de/lists/ssh.txt',
    'cins-army': 'http://cinsscore.com/list/ci-badguys.txt',
    'spamhaus-drop': 'https://www.spamhaus.org/drop/drop.txt',
    'spamhaus-edrop': 'https://www.spamhaus.org/drop/edrop.txt',
}

try:
    from zoneinfo import ZoneInfo
    LOCAL_TZ = ZoneInfo(os.environ.get('HOST_TZ', 'Europe/Paris'))
except Exception:  # tzdata absent -> fallback UTC (décalage signalé au log)
    LOCAL_TZ = timezone.utc

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL,
  uid INTEGER,
  pid INTEGER,
  source TEXT NOT NULL,
  tty TEXT,
  ip TEXT,
  login_at TEXT NOT NULL,
  logout_at TEXT,
  detail TEXT,
  geo_country TEXT,
  geo_region TEXT,
  geo_city TEXT,
  geo_lat REAL,
  geo_lon REAL,
  geo_isp TEXT,
  label TEXT,
  dedup_key TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(username, login_at);
CREATE INDEX IF NOT EXISTS idx_sessions_login ON sessions(login_at);

CREATE TABLE IF NOT EXISTS commands (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL,
  uid INTEGER,
  run_as TEXT,
  executed_at TEXT,
  command TEXT NOT NULL,
  cwd TEXT,
  tty TEXT,
  source TEXT NOT NULL,
  dedup_key TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_commands_user ON commands(username, executed_at);
CREATE INDEX IF NOT EXISTS idx_commands_ts ON commands(executed_at);

CREATE TABLE IF NOT EXISTS auth_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_type TEXT NOT NULL,
  username TEXT,
  ip TEXT,
  occurred_at TEXT NOT NULL,
  detail TEXT,
  geo_country TEXT,
  geo_city TEXT,
  label TEXT,
  dedup_key TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON auth_events(occurred_at);

CREATE TABLE IF NOT EXISTS geo_cache (
  ip TEXT PRIMARY KEY,
  country TEXT, region TEXT, city TEXT,
  lat REAL, lon REAL, isp TEXT,
  fetched_at TEXT
);

CREATE TABLE IF NOT EXISTS collector_state (
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE TABLE IF NOT EXISTS bans (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ip TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  source TEXT NOT NULL DEFAULT 'manual',
  reason TEXT,
  requested_by TEXT,
  created_at TEXT NOT NULL,
  removed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_bans_active ON bans(active);
CREATE INDEX IF NOT EXISTS idx_bans_ip ON bans(ip, active);

CREATE TABLE IF NOT EXISTS ban_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ip TEXT NOT NULL,
  action TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  requested_by TEXT,
  reason TEXT,
  created_at TEXT NOT NULL,
  done_at TEXT,
  error TEXT
);

CREATE TABLE IF NOT EXISTS blocklist_exceptions (
  ip TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS whitelist (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cidr TEXT NOT NULL,
  note TEXT,
  added_by TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'static',
  token TEXT,
  last_knock_at TEXT
);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE TABLE IF NOT EXISTS unix_users (
  username TEXT PRIMARY KEY,
  uid INTEGER,
  shell TEXT,
  locked INTEGER NOT NULL DEFAULT 0,
  has_keys INTEGER NOT NULL DEFAULT 0,
  last_login TEXT,
  failed_logins INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT
);

CREATE TABLE IF NOT EXISTS user_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL,
  action TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  requested_by TEXT,
  result TEXT,
  created_at TEXT NOT NULL,
  done_at TEXT,
  error TEXT
);

CREATE TABLE IF NOT EXISTS host_health (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  collected_at TEXT NOT NULL,
  payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mcp_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  client_id TEXT NOT NULL,
  method TEXT,
  tool TEXT,
  arguments TEXT,
  result_status TEXT,
  called_at TEXT NOT NULL,
  ip TEXT
);
"""

# Timestamps : ISO 8601 (Ubuntu 24.x) ou syslog legacy (Mon DD hh:mm:ss)
ISO_TS = re.compile(
    r'^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.\d+)?([+-]\d{2}:?\d{2}|Z)\s+\S+\s+(.*)$')
SYSLOG_TS = re.compile(r'^(\w{3})\s+(\d{1,2})\s+(\d{2}):(\d{2}):(\d{2})\s+(\S+)\s+(.*)$')
MONTHS = {m: i + 1 for i, m in enumerate(
    ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
     'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'])}

SSHD = r'sshd(?:-session|-pam)?'
RE_ACCEPTED = re.compile(
    r'^' + SSHD + r'\[(\d+)\]: Accepted \S+ for (invalid user )?(\S+) from (\S+) port (\d+)')
RE_SSH_SESSION = re.compile(
    r'^' + SSHD + r'\[(\d+)\]: pam_unix\(sshd:session\): session (opened|closed) for user (\S+)')
RE_DISCONNECT = re.compile(
    r'^' + SSHD + r'\[(\d+)\]: (?:Disconnected from user|Received disconnect|Connection closed)')
RE_FAILED = re.compile(
    r'^' + SSHD + r'\[(\d+)\]: Failed \S+ for (invalid user )?(\S+) from (\S+) port (\d+)')
RE_INVALID = re.compile(r'^' + SSHD + r'\[(\d+)\]: Invalid user (\S+) from (\S+)')
RE_SUDO_CMD = re.compile(
    r'^sudo:\s+(\S+)\s+:\s+TTY=(\S+)\s+;\s+PWD=(\S+)\s+;\s+USER=(\S+)\s+;\s+COMMAND=(.*)$')
RE_SUDO_FAIL = re.compile(
    r'^sudo:\s+pam_unix\(sudo:auth\): authentication failure.*user=(\S+)')
RE_SU_OPEN = re.compile(
    r'^(?:su|su-l)\[\d+\]: pam_unix\(su(?:-l)?:session\): session opened for user (\S+)(?:\(uid=\d+\))? by (\S+)')
RE_SU_CLOSE = re.compile(
    r'^(?:su|su-l)\[\d+\]: pam_unix\(su(?:-l)?:session\): session closed for user (\S+)')


def log(msg):
    print(f"[collector {datetime.now().isoformat(timespec='seconds')}] {msg}", flush=True)


def local_ts_to_iso(mon, day, hh, mm, ss, reference=None):
    """Convertit un timestamp syslog (année implicite, heure locale) en ISO UTC.

    L'année est déduite de la date courante ; si la date calculée est dans le
    futur (>1 jour), on retire un an (rotation de fin d'année).
    """
    ref = reference or datetime.now()
    year = ref.year
    try:
        naive = datetime(year, MONTHS[mon], int(day), int(hh), int(mm), int(ss))
    except (ValueError, KeyError):
        return None
    if (naive - ref).days > 1:
        naive = naive.replace(year=year - 1)
    return naive.replace(tzinfo=LOCAL_TZ).astimezone(timezone.utc).isoformat()


class StateDB:
    def __init__(self, conn):
        self.conn = conn

    def get(self, key, default=None):
        row = self.conn.execute(
            'SELECT value FROM collector_state WHERE key=?', (key,)).fetchone()
        return row[0] if row else default

    def set(self, key, value):
        self.conn.execute(
            'INSERT OR REPLACE INTO collector_state (key, value) VALUES (?, ?)',
            (key, str(value)))


class FileTracker:
    """Lecture incrémentale de fichiers avec gestion de rotation."""

    def __init__(self, state):
        self.state = state

    def read_new(self, path):
        """Retourne les nouvelles lignes du fichier, ou [] si rien de nouveau.

        Détecte la rotation (inode change ou fichier réduit) et repart de zéro.
        """
        try:
            st = os.stat(path)
        except OSError:
            return []
        saved = self.state.get(f'offset:{path}')
        offset = 0
        if saved:
            saved_inode, saved_size, saved_off = saved.split(':')
            if int(saved_inode) == st.st_ino and int(saved_size) == st.st_size \
                    and path.endswith('.gz'):
                return []  # un .gz déjà lu ne change plus
            if int(saved_inode) == st.st_ino and int(saved_size) <= st.st_size:
                offset = int(saved_off)
            # sinon : rotation ou troncature -> repartir de 0
        opener = gzip.open if path.endswith('.gz') else open
        try:
            with opener(path, 'rt', errors='replace') as f:
                if offset:
                    f.seek(offset)
                data = f.read()
        except OSError:
            return []
        if not data:
            return []
        new_offset = st.st_size
        self.state.set(f'offset:{path}', f'{st.st_ino}:{st.st_size}:{new_offset}')
        return data.splitlines()


def load_passwd():
    """uid -> username depuis /etc/passwd de l'hôte."""
    mapping = {}
    try:
        with open(f'{HOST_ROOT}/etc/passwd') as f:
            for line in f:
                parts = line.split(':')
                if len(parts) >= 3:
                    try:
                        mapping[int(parts[2])] = parts[0]
                    except ValueError:
                        pass
    except OSError:
        pass
    return mapping


def auth_log_files():
    """Fichiers auth.log triés du plus ancien au plus récent."""
    logdir = f'{HOST_ROOT}/var/log'
    candidates = []
    try:
        for name in os.listdir(logdir):
            if re.match(r'^auth\.log(\.\d+(\.gz)?)?$', name):
                candidates.append(os.path.join(logdir, name))
    except OSError:
        return []

    def order(path):
        name = os.path.basename(path)
        if name == 'auth.log':
            return 9999  # courant en dernier
        m = re.search(r'\.(\d+)', name)
        return 9998 - int(m.group(1)) if m else 0
    return sorted(candidates, key=order)


class Collector:
    def __init__(self):
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        self.conn = sqlite3.connect(DB_PATH, timeout=30)
        self.conn.execute('PRAGMA journal_mode=WAL')
        self.conn.execute('PRAGMA busy_timeout=30000')
        self.conn.executescript(SCHEMA)
        # Migration douce : colonnes ajoutées après coup
        for table in ('sessions', 'auth_events'):
            cols = [r[1] for r in self.conn.execute(
                f'PRAGMA table_info({table})')]
            if 'label' not in cols:
                self.conn.execute(f'ALTER TABLE {table} ADD COLUMN label TEXT')
        wl_cols = [r[1] for r in self.conn.execute(
            'PRAGMA table_info(whitelist)')]
        for col, ddl in (
                ('kind', "ALTER TABLE whitelist ADD COLUMN kind TEXT NOT NULL DEFAULT 'static'"),
                ('token', 'ALTER TABLE whitelist ADD COLUMN token TEXT'),
                ('last_knock_at', 'ALTER TABLE whitelist ADD COLUMN last_knock_at TEXT')):
            if col not in wl_cols:
                self.conn.execute(ddl)
        self.conn.execute(
            'CREATE UNIQUE INDEX IF NOT EXISTS idx_whitelist_token '
            'ON whitelist(token) WHERE token IS NOT NULL')
        self.state = StateDB(self.conn)
        self.tracker = FileTracker(self.state)
        self.passwd = load_passwd()
        self.open_sessions = {}  # sshd pid -> session id

    def uid_of(self, username):
        for uid, name in self.passwd.items():
            if name == username:
                return uid
        return None

    # ---------- auth.log ----------

    def parse_auth_logs(self):
        for path in auth_log_files():
            for line in self.tracker.read_new(path):
                self._parse_auth_line(line)
        self.conn.commit()

    def _parse_auth_line(self, line):
        m = ISO_TS.match(line)
        if m:
            raw, offset, rest = m.groups()
            ts = datetime.fromisoformat(
                raw + (offset.replace('Z', '+00:00')
                       if len(offset) == 1 else offset)).astimezone(
                timezone.utc).isoformat()
        else:
            m = SYSLOG_TS.match(line)
            if not m:
                return
            mon, day, hh, mm, ss, _host, rest = m.groups()
            ts = local_ts_to_iso(mon, day, hh, mm, ss)
            if not ts:
                return

        m = RE_ACCEPTED.match(rest)
        if m:
            pid, invalid, user, ip, port = m.groups()
            if invalid:
                self._auth_event('invalid_user', user, ip, ts, f'accepted? pid={pid}')
                return
            key = f'ssh-open:{pid}:{ts}'
            try:
                cur = self.conn.execute(
                    '''INSERT INTO sessions
                       (username, uid, pid, source, ip, login_at, dedup_key)
                       VALUES (?,?,?,?,?,?,?)''',
                    (user, self.uid_of(user), int(pid), 'ssh', ip, ts, key))
                self.open_sessions[int(pid)] = cur.lastrowid
            except sqlite3.IntegrityError:
                row = self.conn.execute(
                    'SELECT id FROM sessions WHERE dedup_key=?', (key,)).fetchone()
                if row:
                    self.open_sessions[int(pid)] = row[0]
            return

        m = RE_SSH_SESSION.match(rest)
        if m:
            pid, action, user = m.groups()
            pid = int(pid)
            user = user.split('(')[0]
            if action == 'closed':
                sid = self.open_sessions.get(pid)
                if sid is None:
                    row = self.conn.execute(
                        '''SELECT id FROM sessions
                           WHERE pid=? AND username=? AND logout_at IS NULL
                           ORDER BY login_at DESC LIMIT 1''', (pid, user)).fetchone()
                    sid = row[0] if row else None
                if sid:
                    self.conn.execute(
                        'UPDATE sessions SET logout_at=? WHERE id=?', (ts, sid))
                    self.open_sessions.pop(pid, None)
            return

        m = RE_DISCONNECT.match(rest)
        if m:
            pid = int(m.group(1))
            sid = self.open_sessions.get(pid)
            if sid is None:
                row = self.conn.execute(
                    '''SELECT id FROM sessions
                       WHERE pid=? AND logout_at IS NULL
                       ORDER BY login_at DESC LIMIT 1''', (pid,)).fetchone()
                sid = row[0] if row else None
            if sid:
                self.conn.execute(
                    'UPDATE sessions SET logout_at=? WHERE id=?', (ts, sid))
                self.open_sessions.pop(pid, None)
            return

        m = RE_FAILED.match(rest)
        if m:
            _pid, invalid, user, ip, _port = m.groups()
            self._auth_event('failed_login', user, ip, ts,
                             'invalid user' if invalid else None)
            return

        m = RE_INVALID.match(rest)
        if m:
            _pid, user, ip = m.groups()
            self._auth_event('invalid_user', user, ip, ts, None)
            return

        m = RE_SUDO_CMD.match(rest)
        if m:
            user, tty, pwd, run_as, cmd = m.groups()
            key = 'sudo:' + hashlib.sha1(
                f'{user}|{tty}|{pwd}|{run_as}|{cmd}|{ts}'.encode()).hexdigest()
            self._command(user, run_as, ts, cmd.strip(), pwd, tty, 'sudo', key)
            return

        m = RE_SUDO_FAIL.match(rest)
        if m:
            self._auth_event('sudo_auth_failure', m.group(1), None, ts, None)
            return

        m = RE_SU_OPEN.match(rest)
        if m:
            target, caller = m.groups()
            target = target.split('(')[0]
            caller = caller.split('(')[0] or 'root'
            key = f'su:{target}:{caller}:{ts}'
            try:
                self.conn.execute(
                    '''INSERT INTO sessions
                       (username, uid, source, login_at, detail, dedup_key)
                       VALUES (?,?,?,?,?,?)''',
                    (target, self.uid_of(target), 'su', ts,
                     f'via su par {caller}', key))
            except sqlite3.IntegrityError:
                pass
            return

        m = RE_SU_CLOSE.match(rest)
        if m:
            user = m.group(1)
            row = self.conn.execute(
                '''SELECT id FROM sessions
                   WHERE username=? AND source='su' AND logout_at IS NULL
                   ORDER BY login_at DESC LIMIT 1''', (user,)).fetchone()
            if row:
                self.conn.execute(
                    'UPDATE sessions SET logout_at=? WHERE id=?', (ts, row[0]))

    def _auth_event(self, etype, user, ip, ts, detail):
        key = 'ev:' + hashlib.sha1(
            f'{etype}|{user}|{ip}|{ts}'.encode()).hexdigest()
        try:
            self.conn.execute(
                '''INSERT INTO auth_events
                   (event_type, username, ip, occurred_at, detail, dedup_key)
                   VALUES (?,?,?,?,?,?)''',
                (etype, user, ip, ts, detail, key))
        except sqlite3.IntegrityError:
            pass

    def _command(self, user, run_as, ts, cmd, cwd, tty, source, key):
        try:
            self.conn.execute(
                '''INSERT INTO commands
                   (username, uid, run_as, executed_at, command, cwd, tty, source, dedup_key)
                   VALUES (?,?,?,?,?,?,?,?,?)''',
                (user, self.uid_of(user), run_as, ts, cmd, cwd, tty, source, key))
        except sqlite3.IntegrityError:
            pass

    # ---------- wtmp ----------

    UTMP_FMT = '<ii32s4s32s256shhiii4i20s'
    UTMP_SIZE = 384
    USER_PROCESS = 7
    DEAD_PROCESS = 8

    def parse_wtmp(self):
        for name in ('wtmp.1', 'wtmp'):
            path = f'{HOST_ROOT}/var/log/{name}'
            lines = self._wtmp_records(path)
            if not lines:
                continue
            for rtype, pid, line_, user, host, ts in lines:
                if rtype == self.USER_PROCESS and user:
                    ip = host if re.match(r'^\d+\.\d+\.\d+\.\d+$', host) else None
                    key = f'wtmp:{pid}:{line_}:{ts}'
                    try:
                        cur = self.conn.execute(
                            '''INSERT INTO sessions
                               (username, uid, pid, source, tty, ip, login_at, dedup_key)
                               VALUES (?,?,?,?,?,?,?,?)''',
                            (user, self.uid_of(user), pid, 'wtmp', line_, ip, ts, key))
                        self.open_sessions[f'w{pid}'] = cur.lastrowid
                    except sqlite3.IntegrityError:
                        row = self.conn.execute(
                            'SELECT id FROM sessions WHERE dedup_key=?', (key,)).fetchone()
                        if row:
                            self.open_sessions[f'w{pid}'] = row[0]
                elif rtype == self.DEAD_PROCESS:
                    sid = self.open_sessions.pop(f'w{pid}', None)
                    if sid is None:
                        row = self.conn.execute(
                            '''SELECT id FROM sessions
                               WHERE pid=? AND logout_at IS NULL
                               ORDER BY login_at DESC LIMIT 1''', (pid,)).fetchone()
                        sid = row[0] if row else None
                    if sid:
                        self.conn.execute(
                            'UPDATE sessions SET logout_at=? WHERE id=?', (ts, sid))
        self.conn.commit()

    def _wtmp_records(self, path):
        """Lecture incrémentale de wtmp (append-only) — offset persistant."""
        try:
            st = os.stat(path)
        except OSError:
            return []
        marker = self.state.get(f'wtmp:{path}')
        offset = 0
        if marker:
            saved_inode, saved_off = marker.split(':')
            if int(saved_inode) == st.st_ino and int(saved_off) <= st.st_size:
                offset = int(saved_off)
        try:
            with open(path, 'rb') as f:
                f.seek(offset)
                data = f.read()
        except OSError:
            return []
        self.state.set(f'wtmp:{path}', f'{st.st_ino}:{st.st_size}')
        records = []
        for off in range(0, len(data) - self.UTMP_SIZE + 1, self.UTMP_SIZE):
            try:
                r = struct.unpack(self.UTMP_FMT, data[off:off + self.UTMP_SIZE])
            except struct.error:
                continue
            rtype, pid = r[0], r[1]
            if rtype not in (self.USER_PROCESS, self.DEAD_PROCESS):
                continue
            line_ = r[2].split(b'\0')[0].decode('ascii', 'replace')
            user = r[4].split(b'\0')[0].decode('utf-8', 'replace')
            host = r[5].split(b'\0')[0].decode('utf-8', 'replace')
            ts_sec = r[8]
            if ts_sec <= 0:
                continue
            ts = datetime.fromtimestamp(ts_sec, tz=timezone.utc).isoformat()
            records.append((rtype, pid, line_, user, host, ts))
        return records

    # ---------- auditd ----------

    def parse_auditd(self):
        auditdir = f'{HOST_ROOT}/var/log/audit'
        try:
            files = sorted(
                (os.path.join(auditdir, n) for n in os.listdir(auditdir)
                 if n.startswith('audit.log')),
                key=lambda p: (os.path.basename(p) == 'audit.log', p))
        except OSError:
            return
        events = {}
        for path in files:
            for line in self.tracker.read_new(path):
                m = re.search(r'msg=audit\((\d+)\.\d+:(\d+)\)', line)
                if not m:
                    continue
                eid = f'{m.group(1)}.{m.group(2)}'
                ev = events.setdefault(eid, {})
                if line.startswith('type=SYSCALL'):
                    for kv in line.split():
                        if '=' in kv:
                            k, v = kv.split('=', 1)
                            if k in ('auid', 'uid', 'tty', 'pid'):
                                ev[k] = v
                elif line.startswith('type=EXECVE'):
                    ev['execve'] = line
                elif line.startswith('type=CWD'):
                    m2 = re.search(r'cwd="([^"]*)"', line)
                    if m2:
                        ev['cwd'] = m2.group(1)
        for eid, ev in events.items():
            if 'execve' not in ev or 'auid' not in ev:
                continue
            try:
                auid = int(ev['auid'])
            except ValueError:
                continue
            if auid < 1000 or auid == 4294967295:
                continue
            args = re.findall(r'a(\d+)=(?:"([^"]*)"|([0-9A-Fa-f]+)|(\S+))',
                              ev['execve'])
            if not args:
                continue
            parts = []
            for _idx, quoted, hexed, bare in sorted(
                    args, key=lambda a: int(a[0])):
                if quoted:
                    parts.append(quoted)
                elif hexed:
                    try:
                        parts.append(bytes.fromhex(hexed).decode('utf-8', 'replace'))
                    except ValueError:
                        parts.append(hexed)
                else:
                    parts.append(bare)
            cmd = ' '.join(parts)
            if not cmd:
                continue
            sec = int(eid.split('.')[0])
            ts = datetime.fromtimestamp(sec, tz=timezone.utc).isoformat()
            try:
                uid = int(ev.get('uid', auid))
            except ValueError:
                uid = auid
            self._command(
                self.passwd.get(auid, str(auid)),
                self.passwd.get(uid, str(uid)),
                ts, cmd, ev.get('cwd'), ev.get('tty'),
                'auditd', f'auditd:{eid}')
        self.conn.commit()

    # ---------- bash_history ----------

    def parse_histories(self):
        candidates = [f'{HOST_ROOT}/root/.bash_history']
        homes = f'{HOST_ROOT}/home'
        try:
            for d in os.listdir(homes):
                candidates.append(os.path.join(homes, d, '.bash_history'))
        except OSError:
            pass
        for path in candidates:
            if not os.path.isfile(path):
                continue
            try:
                st = os.stat(path)
            except OSError:
                continue
            user = self.passwd.get(st.st_uid)
            if not user:
                user = os.path.basename(os.path.dirname(path))
            pending_ts = None
            for line in self.tracker.read_new(path):
                line = line.rstrip('\n')
                if not line.strip():
                    continue
                m = re.match(r'^#(\d{9,11})$', line.strip())
                if m:
                    pending_ts = datetime.fromtimestamp(
                        int(m.group(1)), tz=timezone.utc).isoformat()
                    continue
                key = 'bh:' + hashlib.sha1(
                    f'{path}|{line}'.encode('utf-8', 'replace')).hexdigest()
                self._command(user, None, pending_ts, line, None, None,
                              'bash_history', key)
                pending_ts = None
        self.conn.commit()

    # ---------- GeoIP + labels ----------

    def github_actions_nets(self):
        """Ranges CIDR officielles GitHub Actions (api.github.com/meta, cache 24h)."""
        cached = self.state.get('github_actions_cidrs')
        ts = self.state.get('github_actions_ts')
        if not cached or not ts or time.time() - float(ts) > 86400:
            try:
                req = urllib.request.Request(
                    'https://api.github.com/meta',
                    headers={'User-Agent': 'vps-audit-collector'})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    meta = json.loads(resp.read())
                cidrs = meta.get('actions', [])
                self.state.set('github_actions_cidrs', json.dumps(cidrs))
                self.state.set('github_actions_ts', str(time.time()))
                cached = json.dumps(cidrs)
            except Exception as exc:
                log(f'github meta error: {exc}')
        nets = []
        for c in json.loads(cached) if cached else []:
            try:
                nets.append(ipaddress.ip_network(c))
            except ValueError:
                pass
        return nets

    def label_ips(self):
        """Tague les IPs connues (GitHub Actions) sur sessions et auth_events."""
        nets = self.github_actions_nets()
        if not nets:
            return
        rows = self.conn.execute(
            '''SELECT DISTINCT ip FROM sessions
               WHERE ip IS NOT NULL AND ip != '' AND label IS NULL
               UNION
               SELECT DISTINCT ip FROM auth_events
               WHERE ip IS NOT NULL AND ip != '' AND label IS NULL''').fetchall()
        for (ip,) in rows:
            try:
                addr = ipaddress.ip_address(ip)
            except ValueError:
                continue
            if any(addr in n for n in nets):
                self.conn.execute(
                    'UPDATE sessions SET label=? WHERE ip=? AND label IS NULL',
                    ('GitHub Actions', ip))
                self.conn.execute(
                    'UPDATE auth_events SET label=? WHERE ip=? AND label IS NULL',
                    ('GitHub Actions', ip))
        self.conn.commit()

    def enrich_geo(self):
        if not GEOIP_ENABLED:
            return
        # Les IPs des sessions sont prioritaires (peu nombreuses et utiles)
        session_ips = [r[0] for r in self.conn.execute(
            '''SELECT DISTINCT ip FROM sessions
               WHERE ip IS NOT NULL AND ip != '' AND geo_country IS NULL''').fetchall()]
        event_ips = [r[0] for r in self.conn.execute(
            '''SELECT DISTINCT ip FROM auth_events
               WHERE ip IS NOT NULL AND ip != '' AND geo_country IS NULL''').fetchall()]
        ips = session_ips + [ip for ip in event_ips if ip not in set(session_ips)]
        results = {}
        for row in self.conn.execute(
                'SELECT ip, country, region, city, lat, lon, isp FROM geo_cache'):
            results[row[0]] = row[1:]
        todo = [ip for ip in ips if ip not in results]
        for ip in todo:
            try:
                addr = ipaddress.ip_address(ip)
                if addr.is_private or addr.is_loopback or addr.is_link_local:
                    results[ip] = ('LAN', '', 'LAN', None, None, 'privée')
            except ValueError:
                continue
        batch = [ip for ip in todo if ip not in results]
        for i in range(0, min(len(batch), 1500), 100):
            chunk = batch[i:i + 100]
            try:
                req = urllib.request.Request(
                    GEOIP_URL,
                    data=json.dumps(
                        [{'query': ip,
                          'fields': 'status,country,regionName,city,lat,lon,isp,query'}
                         for ip in chunk]).encode(),
                    headers={'Content-Type': 'application/json'})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    payload = json.loads(resp.read())
                for item in payload:
                    ip = item.get('query')
                    if item.get('status') == 'success':
                        results[ip] = (
                            item.get('country'), item.get('regionName'),
                            item.get('city'), item.get('lat'), item.get('lon'),
                            item.get('isp'))
                    else:
                        results[ip] = ('?', '', '?', None, None, None)
            except Exception as exc:
                log(f'geoip error: {exc}')
                break
            time.sleep(4)  # respecte la limite ip-api (15 req/min)
        now = datetime.now(tz=timezone.utc).isoformat()
        for ip, geo in results.items():
            self.conn.execute(
                '''INSERT OR REPLACE INTO geo_cache
                   (ip, country, region, city, lat, lon, isp, fetched_at)
                   VALUES (?,?,?,?,?,?,?,?)''',
                (ip, *geo, now))
        for ip, geo in results.items():
            country, region, city, lat, lon, isp = geo
            self.conn.execute(
                '''UPDATE sessions SET geo_country=?, geo_region=?, geo_city=?,
                   geo_lat=?, geo_lon=?, geo_isp=? WHERE ip=? AND geo_country IS NULL''',
                (country, region, city, lat, lon, isp, ip))
            self.conn.execute(
                '''UPDATE auth_events SET geo_country=?, geo_city=?
                   WHERE ip=? AND geo_country IS NULL''',
                (country, city, ip))
        self.conn.commit()

    # ---------- Bans (ipset + iptables sur l'hôte) ----------

    def run_host(self, args, input_data=None):
        """Exécute une commande dans les namespaces de l'init hôte (root)."""
        return subprocess.run(
            ['nsenter', '-t', '1', '-m', '-u', '-i', '-n', '-p'] + args,
            input=input_data, capture_output=True, text=True, timeout=120)

    def ensure_firewall(self):
        """Garantit l'ipset et la règle iptables (vérifié à chaque cycle)."""
        r = self.run_host(
            ['ipset', 'create', IPSET, 'hash:net', '-exist'])
        if r.returncode != 0:
            log(f'ipset create KO: {r.stderr.strip()}')
            return False
        r = self.run_host(
            ['iptables', '-C', 'INPUT', '-m', 'set',
             '--match-set', IPSET, 'src', '-j', 'DROP'])
        if r.returncode != 0:
            r = self.run_host(
                ['iptables', '-I', 'INPUT', '1', '-m', 'set',
                 '--match-set', IPSET, 'src', '-j', 'DROP'])
            if r.returncode != 0:
                log(f'iptables insert KO: {r.stderr.strip()}')
                return False
            log(f'règle iptables DROP -> {IPSET} ajoutée')
        # Après un reboot l'ipset est vide : forcer une resync complète
        r = self.run_host(['ipset', 'list', IPSET, '-t'])
        if 'Number of entries: 0' in r.stdout:
            log('ipset vide — resync forcée')
            now = datetime.now(tz=timezone.utc).isoformat()
            for (ip,) in self.conn.execute(
                    "SELECT DISTINCT ip FROM bans WHERE active=1 "
                    "AND source='manual'"):
                self.run_host(['ipset', 'add', IPSET, ip, '-exist'])
            self.state.set('blocklist_ts', '0')
        return True

    def _is_bannable(self, ip):
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return False
        return addr.is_global

    def process_ban_requests(self):
        rows = self.conn.execute(
            "SELECT id, ip, action, requested_by, reason FROM ban_requests "
            "WHERE status='pending' ORDER BY id").fetchall()
        for rid, ip, action, by, reason in rows:
            now = datetime.now(tz=timezone.utc).isoformat()
            if not self._is_bannable(ip):
                self.conn.execute(
                    "UPDATE ban_requests SET status='error', done_at=?, "
                    "error=? WHERE id=?",
                    (now, 'IP invalide ou non routable', rid))
                continue
            # garde-fou : ne jamais bannir une IP avec une session ouverte
            open_sess = self.conn.execute(
                'SELECT count(*) FROM sessions WHERE ip=? AND logout_at IS NULL',
                (ip,)).fetchone()[0]
            if action == 'ban' and open_sess:
                self.conn.execute(
                    "UPDATE ban_requests SET status='error', done_at=?, "
                    "error=? WHERE id=?",
                    (now, 'session active depuis cette IP — refusé', rid))
                continue
            if action == 'ban':
                r = self.run_host(['ipset', 'add', IPSET, ip, '-exist'])
                if r.returncode == 0:
                    self.conn.execute(
                        'INSERT INTO bans (ip, active, source, reason, '
                        'requested_by, created_at) VALUES (?,1,?,?,?,?)',
                        (ip, 'manual', reason, by, now))
            else:  # unban
                r = self.run_host(['ipset', 'del', IPSET, ip, '-exist'])
                if r.returncode == 0:
                    self.conn.execute(
                        "UPDATE bans SET active=0, removed_at=? "
                        "WHERE ip=? AND active=1", (now, ip))
                    self.conn.execute(
                        'INSERT OR IGNORE INTO blocklist_exceptions (ip) '
                        'VALUES (?)', (ip,))
            self.conn.execute(
                "UPDATE ban_requests SET status=?, done_at=?, error=? "
                "WHERE id=?",
                ('done' if r.returncode == 0 else 'error', now,
                 None if r.returncode == 0 else r.stderr.strip()[:500], rid))
        self.conn.commit()

    # ---------- Comptes unix (inventaire + actions admin) ----------

    def collect_unix_users(self):
        """Inventaire des comptes de l'hôte (passwd + shadow + clés)."""
        users = {}
        try:
            with open(f'{HOST_ROOT}/etc/passwd') as f:
                for line in f:
                    p = line.rstrip('\n').split(':')
                    if len(p) < 7:
                        continue
                    try:
                        uid = int(p[2])
                    except ValueError:
                        continue
                    if uid == 0 or uid >= 1000:
                        users[p[0]] = {'uid': uid, 'shell': p[6]}
        except OSError as exc:
            log(f'passwd illisible: {exc}')
            return
        locked = set()
        try:
            with open(f'{HOST_ROOT}/etc/shadow') as f:
                for line in f:
                    p = line.rstrip('\n').split(':')
                    if len(p) > 1 and p[0] in users and p[1].startswith(('!', '*')):
                        locked.add(p[0])
        except OSError as exc:
            log(f'shadow illisible: {exc}')
        last_logins = dict(self.conn.execute(
            'SELECT username, MAX(login_at) FROM sessions GROUP BY username'))
        fails = dict(self.conn.execute(
            "SELECT username, COUNT(*) FROM auth_events "
            "WHERE event_type='failed_login' GROUP BY username"))
        now = datetime.now(tz=timezone.utc).isoformat()
        for name, info in users.items():
            r = self.run_host(
                ['test', '-s', f'/home/{name}/.ssh/authorized_keys'])
            has_keys = 1 if r.returncode == 0 else 0
            if name in ('root',):
                r = self.run_host(
                    ['test', '-s', '/root/.ssh/authorized_keys'])
                has_keys = 1 if r.returncode == 0 else 0
            self.conn.execute(
                'INSERT OR REPLACE INTO unix_users (username, uid, shell, '
                'locked, has_keys, last_login, failed_logins, updated_at) '
                'VALUES (?,?,?,?,?,?,?,?)',
                (name, info['uid'], info['shell'],
                 1 if name in locked else 0, has_keys,
                 last_logins.get(name), fails.get(name, 0), now))
        self.conn.commit()

    def process_user_requests(self):
        """Traite les demandes d'admin des comptes (lock/unlock/reset mdp)."""
        rows = self.conn.execute(
            "SELECT id, username, action FROM user_requests "
            "WHERE status='pending' ORDER BY id").fetchall()
        for rid, username, action in rows:
            now = datetime.now(tz=timezone.utc).isoformat()
            result = None
            error = None
            try:
                exists = self.conn.execute(
                    'SELECT shell FROM unix_users WHERE username=?',
                    (username,)).fetchone()
                if not exists:
                    error = f'compte {username!r} inconnu'
                elif action == 'lock':
                    prev_shell = exists[0]
                    r1 = self.run_host(['usermod', '-L', username])
                    r2 = self.run_host(
                        ['usermod', '-s', '/usr/sbin/nologin', username])
                    if r1.returncode == 0 and r2.returncode == 0:
                        result = f'prev_shell={prev_shell}'
                    else:
                        error = (r1.stderr or r2.stderr).strip()[:300]
                elif action == 'unlock':
                    prev = self.conn.execute(
                        "SELECT result FROM user_requests "
                        "WHERE username=? AND action='lock' AND "
                        "result LIKE 'prev_shell=%' "
                        'ORDER BY id DESC LIMIT 1', (username,)).fetchone()
                    shell = (prev[0].split('=', 1)[1] if prev
                             else '/bin/bash')
                    r1 = self.run_host(['usermod', '-U', username])
                    r2 = self.run_host(['usermod', '-s', shell, username])
                    if r1.returncode != 0 or r2.returncode != 0:
                        error = (r1.stderr or r2.stderr).strip()[:300]
                elif action == 'reset_password':
                    import secrets
                    newpw = secrets.token_urlsafe(9)
                    r = self.run_host(
                        ['chpasswd'],
                        input_data=f'{username}:{newpw}\n')
                    if r.returncode == 0:
                        result = newpw
                    else:
                        error = r.stderr.strip()[:300]
                else:
                    error = f'action {action!r} inconnue'
            except Exception as exc:
                error = repr(exc)[:300]
            self.conn.execute(
                "UPDATE user_requests SET status=?, done_at=?, result=?, "
                "error=? WHERE id=?",
                ('done' if error is None else 'error', now, result,
                 error, rid))
        self.conn.commit()

    def collect_host_health(self):
        """Snapshot santé hôte (docker, disque, charge) pour l'API/MCP."""
        payload = {'collected_at':
                   datetime.now(tz=timezone.utc).isoformat()}
        checks = {
            'docker': ['docker', 'ps', '--format',
                       '{{.Names}}|{{.Status}}'],
            'disk': ['df', '-h', '/'],
            'mem': ['free', '-m'],
            'load': ['cat', '/proc/loadavg'],
            'uptime': ['uptime', '-p'],
        }
        for key, cmd in checks.items():
            try:
                r = self.run_host(cmd)
                payload[key] = r.stdout.strip() if r.returncode == 0 \
                    else f'ERR:{r.stderr.strip()[:200]}'
            except Exception as exc:
                payload[key] = f'ERR:{exc!r}'
        services = {}
        for svc in ('nginx', 'docker', 'mariadb', 'redis-server', 'postfix',
                    'dovecot', 'php8.4-fpm', 'portfolio', 'daphne'):
            r = self.run_host(['systemctl', 'is-active', svc])
            services[svc] = r.stdout.strip() or 'unknown'
        payload['services'] = services
        self.conn.execute(
            'INSERT INTO host_health (collected_at, payload) VALUES (?,?)',
            (payload['collected_at'], json.dumps(payload)))
        # garde les 200 derniers snapshots
        self.conn.execute(
            'DELETE FROM host_health WHERE id NOT IN '
            '(SELECT id FROM host_health ORDER BY id DESC LIMIT 200)')
        self.conn.commit()

    def _fetch_blocklist(self, url):
        try:
            req = urllib.request.Request(
                url, headers={'User-Agent': 'vps-audit-collector'})
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode('utf-8', 'replace')
        except Exception as exc:
            log(f'blocklist fetch KO {url}: {exc}')
            return None
        entries = set()
        for line in raw.splitlines():
            line = line.strip()
            if not line or line.startswith(('#', ';', '//')):
                continue
            token = line.split()[0].split(';')[0]
            if ':' in token:  # l'ipset est family inet (IPv4 uniquement)
                continue
            try:
                entries.add(str(ipaddress.ip_network(token, strict=False))
                            if '/' in token else str(ipaddress.ip_address(token)))
            except ValueError:
                continue
        return entries

    def sync_blocklists(self):
        """Télécharge les listes d'IPs malveillantes et remplit l'ipset.

        La reconstruction se fait via `ipset swap` : les bans manuels sont
        conservés, les entrées de blocklist obsolètes sont retirées.
        """
        last = self.state.get('blocklist_ts', '0')
        if time.time() - float(last) < BLOCKLIST_INTERVAL:
            return
        wanted = {}
        for name, url in BLOCKLISTS.items():
            entries = self._fetch_blocklist(url)
            if entries is None:
                continue
            for e in entries:
                wanted.setdefault(e, name)
            log(f'blocklist {name}: {len(entries)} entrées')
        if not wanted:
            return
        exceptions = {r[0] for r in self.conn.execute(
            'SELECT ip FROM blocklist_exceptions')}
        wanted = {e: s for e, s in wanted.items() if e not in exceptions}
        manual = [r[0] for r in self.conn.execute(
            "SELECT DISTINCT ip FROM bans WHERE active=1 AND source='manual'")]

        # Recharge l'ipset en une passe : set temporaire -> swap
        lines = [f'create {IPSET}_tmp hash:net -exist']
        lines += [f'add {IPSET}_tmp {e} -exist' for e in wanted]
        lines += [f'add {IPSET}_tmp {e} -exist' for e in manual]
        lines += [f'swap {IPSET}_tmp {IPSET}', f'destroy {IPSET}_tmp']
        r = self.run_host(['ipset', 'restore', '-exist'],
                          input_data='\n'.join(lines) + '\n')
        if r.returncode != 0:
            log(f'ipset restore KO: {r.stderr.strip()[:300]}')
            return

        # Synchronise la table bans (source=blocklist:*)
        now = datetime.now(tz=timezone.utc).isoformat()
        current = {r[0] for r in self.conn.execute(
            "SELECT DISTINCT ip FROM bans WHERE active=1 "
            "AND source LIKE 'blocklist:%'")}
        for ip in wanted.keys() - current:
            self.conn.execute(
                'INSERT INTO bans (ip, active, source, reason, created_at) '
                'VALUES (?,1,?,?,?)',
                (ip, 'blocklist:' + wanted[ip], 'liste d\'IPs malveillantes', now))
        for ip in current - set(wanted):
            self.conn.execute(
                "UPDATE bans SET active=0, removed_at=? WHERE ip=? AND "
                "active=1 AND source LIKE 'blocklist:%'", (now, ip))
        self.state.set('blocklist_ts', str(time.time()))
        self.conn.commit()
        log(f'blocklist sync: {len(wanted)} entrées actives '
            f'(+{len(manual)} bans manuels)')

    # ---------- Whitelist + auto-ban ----------

    def allow_entries(self):
        """CIDRs autorisés : whitelist manuelle + GitHub Actions + IPs légitimes.

        Les IPs ayant eu une session SSH réussie (90 j) sont incluses
        automatiquement — c'est la protection anti-lockout de base.
        """
        entries = set()
        for (cidr,) in self.conn.execute(
                'SELECT cidr FROM whitelist WHERE active=1'):
            try:
                net = ipaddress.ip_network(cidr, strict=False)
                if net.version == 4 \
                        and not net.network_address.is_unspecified:
                    entries.add(str(net))
            except ValueError:
                pass
        for net in self.github_actions_nets():
            if net.version == 4:
                entries.add(str(net))
        cutoff = (datetime.now(tz=timezone.utc)
                  - __import__('datetime').timedelta(days=90)).isoformat()
        for (ip,) in self.conn.execute(
                'SELECT DISTINCT ip FROM sessions '
                'WHERE ip IS NOT NULL AND ip != ? AND login_at > ?',
                ('', cutoff)):
            try:
                addr = ipaddress.ip_address(ip)
                if addr.version == 4 and addr.is_global:
                    entries.add(ip)
            except ValueError:
                pass
        return entries

    def _is_trusted(self, ip, allow_nets):
        """IP présente dans un réseau de confiance (whitelist/legit/GH)."""
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return False
        return any(addr in n for n in allow_nets)

    def apply_ssh_whitelist(self):
        """Mode whitelist SSH : port 22 réservé aux IPs de confiance.

        Règles hôte (ordre dans INPUT) :
          1) dport 22 + match allow -> ACCEPT
          2) match block -> DROP  (existant)
          3) dport 22 -> DROP
        """
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key='ssh_whitelist'").fetchone()
        mode = row[0] if row else 'off'
        allow_rule = ['-p', 'tcp', '--dport', '22', '-m', 'set',
                      '--match-set', IPSET_ALLOW, 'src', '-j', 'ACCEPT']
        drop_rule = ['-p', 'tcp', '--dport', '22', '-j', 'DROP']
        if mode == 'on':
            entries = sorted(self.allow_entries())
            lines = [f'create {IPSET_ALLOW}_tmp hash:net -exist',
                     f'create {IPSET_ALLOW} hash:net -exist']
            lines += [f'add {IPSET_ALLOW}_tmp {e} -exist' for e in entries]
            lines += [f'swap {IPSET_ALLOW}_tmp {IPSET_ALLOW}',
                      f'destroy {IPSET_ALLOW}_tmp']
            r = self.run_host(['ipset', 'restore', '-exist'],
                              input_data='\n'.join(lines) + '\n')
            if r.returncode != 0:
                log(f'allow ipset restore KO: {r.stderr.strip()[:200]}')
                return
            if not entries:
                log('ATTENTION: whitelist SSH active mais set vide!')
            if self.run_host(['iptables', '-C', 'INPUT'] + allow_rule
                             ).returncode != 0:
                self.run_host(['iptables', '-I', 'INPUT', '1'] + allow_rule)
            if self.run_host(['iptables', '-C', 'INPUT'] + drop_rule
                             ).returncode != 0:
                self.run_host(['iptables', '-I', 'INPUT', '3'] + drop_rule)
                log(f'whitelist SSH ACTIVE — {len(entries)} CIDR autorisés')
        else:
            for rule in (allow_rule, drop_rule):
                self.run_host(['iptables', '-D', 'INPUT'] + rule)

    def auto_ban(self):
        """Bannit automatiquement les IPs avec trop d'échecs récents."""
        allow_nets = []
        for e in self.allow_entries():
            try:
                allow_nets.append(ipaddress.ip_network(e, strict=False))
            except ValueError:
                pass
        cutoff = (datetime.now(tz=timezone.utc)
                  - __import__('datetime').timedelta(
                      minutes=AUTOBAN_WINDOW_MIN)).isoformat()
        rows = self.conn.execute(
            "SELECT ip, count(*) FROM auth_events "
            "WHERE event_type IN ('failed_login','invalid_user') "
            'AND occurred_at > ? GROUP BY ip HAVING count(*) >= ?',
            (cutoff, AUTOBAN_THRESHOLD)).fetchall()
        banned = {r[0] for r in self.conn.execute(
            'SELECT DISTINCT ip FROM bans WHERE active=1')}
        n = 0
        for ip, cnt in rows:
            if ip in banned or not self._is_bannable(ip) \
                    or self._is_trusted(ip, allow_nets):
                continue
            open_sess = self.conn.execute(
                'SELECT count(*) FROM sessions WHERE ip=? AND logout_at IS NULL',
                (ip,)).fetchone()[0]
            if open_sess:
                continue
            r = self.run_host(['ipset', 'add', IPSET, ip, '-exist'])
            if r.returncode == 0:
                self.conn.execute(
                    'INSERT INTO bans (ip, active, source, reason, '
                    'requested_by, created_at) VALUES (?,1,?,?,?,?)',
                    (ip, 'autoban',
                     f'{cnt} échecs en {AUTOBAN_WINDOW_MIN} min', 'collector',
                     datetime.now(tz=timezone.utc).isoformat()))
                banned.add(ip)
                n += 1
        if n:
            self.conn.commit()
            log(f'autoban: {n} IPs bannies (seuil {AUTOBAN_THRESHOLD}/'
                f'{AUTOBAN_WINDOW_MIN}min)')

    def run_once(self):
        self.passwd = load_passwd()
        if BANS_ENABLED:
            self.ensure_firewall()
            self.process_ban_requests()
            self.sync_blocklists()
            self.apply_ssh_whitelist()
        self.parse_auth_logs()
        self.parse_wtmp()
        self.parse_auditd()
        self.parse_histories()
        self.label_ips()
        self.enrich_geo()
        if BANS_ENABLED and AUTOBAN_ENABLED:
            self.auto_ban()
        self.collect_unix_users()
        self.collect_host_health()
        self.process_user_requests()

    def run(self):
        log(f'démarrage — db={DB_PATH} host={HOST_ROOT} interval={INTERVAL}s')
        while True:
            try:
                self.run_once()
            except Exception as exc:
                log(f'ERREUR cycle: {exc!r}')
            try:
                for suffix in ('', '-wal', '-shm'):
                    p = DB_PATH + suffix
                    if os.path.exists(p):
                        os.chown(p, DB_UID, DB_GID)
                        os.chmod(p, 0o664)
            except OSError:
                pass
            time.sleep(INTERVAL)


if __name__ == '__main__':
    Collector().run()
