# -*- coding: utf-8 -*-
"""
ДНЕВНИК PRO — версия 3.6
Android / Pydroid 3 / Kivy + SQLite

Запуск:
    1. В Pydroid 3 установи Kivy (если ещё не установлен).
    2. Открой diary_pro_v3.py и нажми Run.

Внешние библиотеки: только Kivy.
SQLite входит в стандартную библиотеку Python.
Почему без обязательного KivyMD/Matplotlib: на Android/Pydroid версии
этих пакетов могут конфликтовать; интерфейс и графики здесь сделаны
средствами Kivy, а данные надёжно хранятся в SQLite.

Возможности:
- два независимых профиля;
- оценки с датой, типом работы и комментарием;
- ввод сегодняшних и прошлых оценок, в том числе за I и II четверти;
- четыре четверти, средние и ручные итоговые оценки;
- предметы и расписание;
- календарные события и контрольные;
- история оценок, фильтрация по четверти и предмету;
- редактирование и удаление записей;
- резервное копирование SQLite;
- импорт старого diary_pro_data.json, если он лежит рядом с файлом.
"""
import os
import json
import sqlite3
import shutil
import calendar
from datetime import datetime, date, timedelta

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.core.window import Window
from kivy.utils import get_color_from_hex, platform
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.screenmanager import ScreenManager, Screen, SlideTransition
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.spinner import Spinner
from kivy.uix.popup import Popup
from kivy.uix.slider import Slider
from kivy.uix.widget import Widget
from kivy.graphics import Color, RoundedRectangle, Line

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.path.join(APP_DIR, "diary_pro_v3.db")
OLD_JSON = os.path.join(APP_DIR, "diary_pro_data.json")
BACKUP_FILE = os.path.join(APP_DIR, "diary_pro_backup.db")

BG = "#090611"
SURFACE = "#120C1D"
CARD = "#1A1228"
CARD2 = "#251A36"
ACCENT = "#9466F2"
MINT = "#49D7A5"
WHITE = "#F2F2F4"
MUTED = "#A0A0A8"
GOLD = "#B99AFB"
RED = "#E56B83"
BLUE = "#9B83F5"
PURPLE = "#9466F2"

QUARTERS = ["I четверть", "II четверть", "III четверть", "IV четверть"]
DAYS = ["Понедельник", "Вторник", "Среда", "Четверг",
        "Пятница", "Суббота", "Воскресенье"]
SHORT_DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
          "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]
GRADE_VALUES = ["2", "3", "4", "5"]
GRADE_ENTRY_VALUES = GRADE_VALUES + ["N"]


def grade_display(value):
    """Показывает отсутствие как статус, а не как школьную оценку."""
    return "N" if str(value).strip().upper() in ("Н", "N") else str(value)
GRADE_TYPES = ["Обычная", "Самостоятельная", "Контрольная",
               "Домашняя работа", "Ответ у доски", "Практическая", "Другое"]
GRADE_COLORS = {
    2: "#FF647C",  # красный
    3: "#FFAD5C",  # оранжевый
    4: "#64B5F6",  # голубой
    5: "#49D7A5",  # зелёный
}


def grade_color(value):
    try:
        return GRADE_COLORS.get(int(value), MUTED)
    except (TypeError, ValueError):
        return MUTED


def color(value):
    return get_color_from_hex(value) if isinstance(value, str) else value


def valid_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except Exception:
        return None


def date_ru(value):
    parsed = valid_date(value)
    return parsed.strftime("%d.%m.%Y") if parsed else str(value)


class Database:
    """SQLite-слой. UI не хранит данные в оперативной памяти как единственный источник."""

    def __init__(self, path):
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = NORMAL")
        self.conn.execute("PRAGMA temp_store = MEMORY")
        self.conn.execute("PRAGMA cache_size = -8000")  # около 8 МБ кэша страниц
        self.create_schema()
        self.ensure_first_profile()
        self.import_legacy_json()

    def create_schema(self):
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            color TEXT NOT NULL DEFAULT '#8290FF',
            UNIQUE(profile_id, name)
        );
        CREATE TABLE IF NOT EXISTS grades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
            quarter TEXT NOT NULL,
            value INTEGER NOT NULL CHECK(value BETWEEN 2 AND 5),
            grade_date TEXT NOT NULL,
            grade_type TEXT NOT NULL DEFAULT 'Обычная',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS finals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
            quarter TEXT NOT NULL,
            value INTEGER NOT NULL CHECK(value BETWEEN 2 AND 5),
            UNIQUE(profile_id, subject_id, quarter)
        );
        CREATE TABLE IF NOT EXISTS lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            weekday INTEGER NOT NULL CHECK(weekday BETWEEN 0 AND 6),
            lesson_order INTEGER NOT NULL DEFAULT 1,
            lesson_time TEXT NOT NULL DEFAULT '',
            subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
            room TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            event_date TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            event_type TEXT NOT NULL DEFAULT 'Событие'
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS homework (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            subject TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            content TEXT NOT NULL DEFAULT '',
            due_date TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_homework_profile_date
            ON homework(profile_id, due_date);
        CREATE TABLE IF NOT EXISTS locked_days (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            day TEXT NOT NULL,
            locked_at TEXT NOT NULL,
            UNIQUE(profile_id, day)
        );
        CREATE INDEX IF NOT EXISTS idx_grades_profile_date
            ON grades(profile_id, grade_date);
        CREATE INDEX IF NOT EXISTS idx_grades_quarter
            ON grades(profile_id, quarter);
        CREATE INDEX IF NOT EXISTS idx_grades_subject_quarter
            ON grades(profile_id, subject_id, quarter);
        CREATE INDEX IF NOT EXISTS idx_events_date
            ON events(profile_id, event_date);
        """)
        self.conn.commit()
        # Миграция: разрешаем буквенную отметку «Н», сохраняя все старые оценки.
        grades_sql = self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='grades'"
        ).fetchone()[0]
        if "CHECK(value BETWEEN 2 AND 5)" in grades_sql:
            self.conn.execute("PRAGMA foreign_keys=OFF")
            self.conn.execute("BEGIN")
            self.conn.execute("""
                CREATE TABLE grades_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                    quarter TEXT NOT NULL,
                    value TEXT NOT NULL CHECK(value IN ('2','3','4','5','Н')),
                    grade_date TEXT NOT NULL,
                    grade_type TEXT NOT NULL DEFAULT 'Обычная',
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
            """)
            self.conn.execute("""
                INSERT INTO grades_new(id,profile_id,subject_id,quarter,value,
                    grade_date,grade_type,note,created_at)
                SELECT id,profile_id,subject_id,quarter,CAST(value AS TEXT),
                    grade_date,grade_type,note,created_at FROM grades
            """)
            self.conn.execute("DROP TABLE grades")
            self.conn.execute("ALTER TABLE grades_new RENAME TO grades")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_grades_profile_date ON grades(profile_id, grade_date)")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_grades_quarter ON grades(profile_id, quarter)")
            self.conn.commit()
            self.conn.execute("PRAGMA foreign_keys=ON")
        # Миграция старой базы: добавляем ручной порядок предметов.
        columns = [row["name"] for row in self.conn.execute("PRAGMA table_info(subjects)")]
        if "sort_order" not in columns:
            self.conn.execute("ALTER TABLE subjects ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
            for profile in self.conn.execute("SELECT id FROM profiles").fetchall():
                rows = self.conn.execute(
                    "SELECT id FROM subjects WHERE profile_id=? ORDER BY name COLLATE NOCASE",
                    (profile["id"],)).fetchall()
                for index, row in enumerate(rows):
                    self.conn.execute(
                        "UPDATE subjects SET sort_order=? WHERE id=?",
                        (index, row["id"]))
            self.conn.commit()

    def ensure_first_profile(self):
        count = self.conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0]
        if count == 0:
            self.conn.execute(
                "INSERT INTO profiles(name, created_at) VALUES(?, ?)",
                ("Ученик 1", datetime.now().isoformat(timespec="seconds")))
            self.conn.commit()
        active = self.get_setting("active_profile", "")
        if not active or not self.conn.execute(
                "SELECT id FROM profiles WHERE id=?", (active,)).fetchone():
            first = self.conn.execute("SELECT id FROM profiles ORDER BY id LIMIT 1").fetchone()
            self.set_setting("active_profile", str(first["id"]))

    def get_setting(self, key, default=""):
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key, value):
        self.conn.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)))
        self.conn.commit()

    def profiles(self):
        return self.conn.execute("SELECT * FROM profiles ORDER BY id").fetchall()

    def profile(self, profile_id):
        return self.conn.execute("SELECT * FROM profiles WHERE id=?",
                                 (profile_id,)).fetchone()

    def add_profile(self, name):
        if len(self.profiles()) >= 2:
            raise ValueError("Можно создать максимум два профиля.")
        cur = self.conn.execute(
            "INSERT INTO profiles(name,created_at) VALUES(?,?)",
            (name, datetime.now().isoformat(timespec="seconds")))
        self.conn.commit()
        return cur.lastrowid

    def rename_profile(self, profile_id, name):
        self.conn.execute("UPDATE profiles SET name=? WHERE id=?", (name, profile_id))
        self.conn.commit()

    def subjects(self, profile_id):
        return self.conn.execute(
            "SELECT * FROM subjects WHERE profile_id=? ORDER BY sort_order, id",
            (profile_id,)).fetchall()

    def add_subject(self, profile_id, name):
        name = name.strip()
        if not name:
            raise ValueError("Введи название предмета.")
        next_order = self.conn.execute(
            "SELECT COALESCE(MAX(sort_order), -1) + 1 FROM subjects WHERE profile_id=?",
            (profile_id,)).fetchone()[0]
        self.conn.execute(
            "INSERT INTO subjects(profile_id,name,sort_order) VALUES(?,?,?)",
            (profile_id, name, next_order))
        self.conn.commit()

    def move_subject(self, profile_id, subject_id, direction):
        rows = list(self.subjects(profile_id))
        index = next((i for i, row in enumerate(rows)
                      if row["id"] == subject_id), None)
        if index is None:
            return
        target = index + int(direction)
        if target < 0 or target >= len(rows):
            return
        first, second = rows[index], rows[target]
        self.conn.execute("UPDATE subjects SET sort_order=? WHERE id=?",
                          (second["sort_order"], first["id"]))
        self.conn.execute("UPDATE subjects SET sort_order=? WHERE id=?",
                          (first["sort_order"], second["id"]))
        self.conn.commit()

    def delete_subject(self, subject_id, profile_id):
        # Защита от удаления предмета другого профиля.
        self.conn.execute(
            "DELETE FROM subjects WHERE id=? AND profile_id=?",
            (subject_id, profile_id))
        self.conn.commit()

    def subject(self, subject_id):
        return self.conn.execute("SELECT * FROM subjects WHERE id=?",
                                 (subject_id,)).fetchone()

    def is_day_locked(self, profile_id, grade_date):
        row = self.conn.execute(
            "SELECT id FROM locked_days WHERE profile_id=? AND day=?",
            (profile_id, grade_date)
        ).fetchone()
        return row is not None

    def lock_day(self, profile_id, grade_date):
        if not valid_date(grade_date):
            raise ValueError("Неверная дата.")
        self.conn.execute("""
            INSERT OR IGNORE INTO locked_days(profile_id, day, locked_at)
            VALUES(?,?,?)
        """, (profile_id, grade_date,
              datetime.now().isoformat(timespec="seconds")))
        self.conn.commit()

    def unlock_day(self, profile_id, grade_date):
        """Снимает блокировку дня, чтобы владелец мог исправить оценки."""
        self.conn.execute(
            "DELETE FROM locked_days WHERE profile_id=? AND day=?",
            (profile_id, grade_date))
        self.conn.commit()

    def add_grade(self, profile_id, subject_id, quarter, value,
                  grade_date, grade_type="Обычная", note=""):
        if quarter not in QUARTERS:
            raise ValueError("Выбери четверть.")
        value = str(value).strip().upper()
        if value not in ("2", "3", "4", "5", "Н"):
            raise ValueError("Выбери оценку от 2 до 5 или укажи отсутствие.")
        if not valid_date(grade_date):
            raise ValueError("Дата должна быть в формате ГГГГ-ММ-ДД.")
        if self.is_day_locked(profile_id, grade_date):
            raise ValueError("Этот день уже сохранён. Изменять оценки нельзя.")
        self.conn.execute("""
            INSERT INTO grades(profile_id,subject_id,quarter,value,grade_date,
                                grade_type,note,created_at)
            VALUES(?,?,?,?,?,?,?,?)
        """, (profile_id, subject_id, quarter, value, grade_date,
              grade_type, note.strip(), datetime.now().isoformat(timespec="seconds")))
        self.conn.commit()

    def update_grade(self, grade_id, subject_id, quarter, value,
                     grade_date, grade_type, note):
        old = self.conn.execute(
            "SELECT profile_id, grade_date FROM grades WHERE id=?",
            (grade_id,)
        ).fetchone()
        if not old:
            raise ValueError("Оценка не найдена.")
        if self.is_day_locked(old["profile_id"], old["grade_date"]):
            raise ValueError("Этот день сохранён. Изменять оценку нельзя.")
        if self.is_day_locked(old["profile_id"], grade_date):
            raise ValueError("Новая дата уже сохранена и заблокирована.")
        if not valid_date(grade_date):
            raise ValueError("Неверная дата.")
        self.conn.execute("""
            UPDATE grades SET subject_id=?, quarter=?, value=?, grade_date=?,
                grade_type=?, note=? WHERE id=?
        """, (subject_id, quarter, str(value).strip().upper(), grade_date, grade_type,
              note.strip(), grade_id))
        self.conn.commit()

    def delete_grade(self, grade_id):
        row = self.conn.execute(
            "SELECT profile_id, grade_date FROM grades WHERE id=?",
            (grade_id,)
        ).fetchone()
        if not row:
            return
        if self.is_day_locked(row["profile_id"], row["grade_date"]):
            raise ValueError("Этот день сохранён. Удалять оценки нельзя.")
        self.conn.execute("DELETE FROM grades WHERE id=?", (grade_id,))
        self.conn.commit()

    def grades(self, profile_id, quarter=None, subject_id=None, limit=None):
        sql = """
            SELECT g.*, s.name AS subject_name
            FROM grades g JOIN subjects s ON s.id=g.subject_id
            WHERE g.profile_id=?
        """
        args = [profile_id]
        if quarter:
            sql += " AND g.quarter=?"
            args.append(quarter)
        if subject_id:
            sql += " AND g.subject_id=?"
            args.append(subject_id)
        sql += " ORDER BY g.grade_date DESC, g.id DESC"
        if limit:
            sql += " LIMIT ?"
            args.append(int(limit))
        return self.conn.execute(sql, args).fetchall()

    def average(self, profile_id, quarter, subject_id=None):
        sql = "SELECT AVG(CASE WHEN value IN ('2','3','4','5') THEN CAST(value AS REAL) END), COUNT(CASE WHEN value IN ('2','3','4','5') THEN 1 END) FROM grades WHERE profile_id=? AND quarter=?"
        args = [profile_id, quarter]
        if subject_id:
            sql += " AND subject_id=?"
            args.append(subject_id)
        row = self.conn.execute(sql, args).fetchone()
        return row[0], row[1]

    def subject_averages(self, profile_id, quarter):
        return self.conn.execute("""
            SELECT s.id, s.name,
                   AVG(CASE WHEN g.value IN ('2','3','4','5') THEN CAST(g.value AS REAL) END) AS avg,
                   COUNT(CASE WHEN g.value IN ('2','3','4','5') THEN g.id END) AS amount
            FROM subjects s LEFT JOIN grades g
              ON g.subject_id=s.id AND g.profile_id=s.profile_id AND g.quarter=?
            WHERE s.profile_id=?
            GROUP BY s.id ORDER BY s.name COLLATE NOCASE
        """, (quarter, profile_id)).fetchall()

    def set_final(self, profile_id, subject_id, quarter, value):
        self.conn.execute("""
            INSERT INTO finals(profile_id,subject_id,quarter,value)
            VALUES(?,?,?,?)
            ON CONFLICT(profile_id,subject_id,quarter)
            DO UPDATE SET value=excluded.value
        """, (profile_id, subject_id, quarter, int(value)))
        self.conn.commit()

    def final_for(self, profile_id, subject_id, quarter):
        row = self.conn.execute("""
            SELECT value FROM finals
            WHERE profile_id=? AND subject_id=? AND quarter=?
        """, (profile_id, subject_id, quarter)).fetchone()
        return row["value"] if row else None

    def add_lesson(self, profile_id, weekday, lesson_time, subject_id, room):
        self.conn.execute("""
            INSERT INTO lessons(profile_id,weekday,lesson_order,lesson_time,subject_id,room)
            VALUES(?,?,?,?,?,?)
        """, (profile_id, weekday, 1, lesson_time, subject_id, room.strip()))
        self.conn.commit()

    def lessons(self, profile_id, weekday=None):
        sql = """
            SELECT l.*, s.name AS subject_name FROM lessons l
            JOIN subjects s ON s.id=l.subject_id WHERE l.profile_id=?
        """
        args = [profile_id]
        if weekday is not None:
            sql += " AND l.weekday=?"
            args.append(weekday)
        sql += " ORDER BY l.weekday, l.id"
        rows = list(self.conn.execute(sql, args).fetchall())

        def lesson_sort_key(lesson):
            raw = (lesson["lesson_time"] or "").strip()
            try:
                parsed = datetime.strptime(raw, "%H:%M").time()
                return (0, parsed.hour * 60 + parsed.minute, lesson["id"])
            except (TypeError, ValueError):
                return (1, 24 * 60, lesson["id"])

        return sorted(rows, key=lesson_sort_key)

    def delete_lesson(self, lesson_id):
        self.conn.execute("DELETE FROM lessons WHERE id=?", (lesson_id,))
        self.conn.commit()

    def add_event(self, profile_id, title, event_date, description, event_type):
        if not valid_date(event_date):
            raise ValueError("Дата должна быть в формате ГГГГ-ММ-ДД.")
        self.conn.execute("""
            INSERT INTO events(profile_id,title,event_date,description,event_type)
            VALUES(?,?,?,?,?)
        """, (profile_id, title.strip(), event_date, description.strip(), event_type))
        self.conn.commit()

    def events(self, profile_id, event_date=None):
        sql = "SELECT * FROM events WHERE profile_id=?"
        args = [profile_id]
        if event_date:
            sql += " AND event_date=?"
            args.append(event_date)
        sql += " ORDER BY event_date"
        return self.conn.execute(sql, args).fetchall()

    def delete_event(self, event_id):
        self.conn.execute("DELETE FROM events WHERE id=?", (event_id,))
        self.conn.commit()

    def add_homework(self, profile_id, subject, title, content, due_date):
        title = title.strip()
        if not title:
            raise ValueError("Напиши название домашней работы.")
        if due_date.strip() and not valid_date(due_date.strip()):
            raise ValueError("Срок нужно указать в формате ГГГГ-ММ-ДД.")
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "INSERT INTO homework(profile_id,subject,title,content,due_date,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
            (profile_id, subject.strip(), title, content.strip(), due_date.strip(), now, now))
        self.conn.commit()

    def update_homework(self, homework_id, profile_id, subject, title, content, due_date):
        title = title.strip()
        if not title:
            raise ValueError("Напиши название домашней работы.")
        if due_date.strip() and not valid_date(due_date.strip()):
            raise ValueError("Срок нужно указать в формате ГГГГ-ММ-ДД.")
        self.conn.execute(
            "UPDATE homework SET subject=?,title=?,content=?,due_date=?,updated_at=? WHERE id=? AND profile_id=?",
            (subject.strip(), title, content.strip(), due_date.strip(),
             datetime.now().isoformat(timespec="seconds"), homework_id, profile_id))
        self.conn.commit()

    def homework(self, profile_id):
        return self.conn.execute(
            "SELECT * FROM homework WHERE profile_id=? ORDER BY CASE WHEN due_date='' THEN 1 ELSE 0 END, due_date, updated_at DESC",
            (profile_id,)).fetchall()

    def delete_homework(self, homework_id, profile_id):
        self.conn.execute("DELETE FROM homework WHERE id=? AND profile_id=?",
                          (homework_id, profile_id))
        self.conn.commit()

    def import_legacy_json(self):
        marker = self.get_setting("legacy_imported", "")
        if marker or not os.path.exists(OLD_JSON):
            return
        try:
            with open(OLD_JSON, "r", encoding="utf-8") as file:
                data = json.load(file)
            students = data.get("students")
            if not students:
                # Старый вариант мог хранить данные прямо в корне.
                students = [data]
            for index, student in enumerate(students[:2]):
                if index == 0:
                    profile_id = self.profiles()[0]["id"]
                    self.rename_profile(profile_id, student.get("name", "Ученик 1"))
                else:
                    profile_id = self.add_profile(student.get("name", "Ученик 2"))
                subject_map = {}
                subjects = set(student.get("subjects", []))
                for q in QUARTERS:
                    subjects.update(student.get("grades", {}).get(q, {}).keys())
                    subjects.update(student.get("finals", {}).get(q, {}).keys())
                for lessons in student.get("schedule", {}).values():
                    for lesson in lessons:
                        if lesson.get("subject"):
                            subjects.add(lesson["subject"])
                for subject_name in sorted(subjects):
                    try:
                        self.add_subject(profile_id, subject_name)
                        found = self.conn.execute(
                            "SELECT id FROM subjects WHERE profile_id=? AND name=?",
                            (profile_id, subject_name)).fetchone()
                        subject_map[subject_name] = found["id"]
                    except sqlite3.IntegrityError:
                        row = self.conn.execute(
                            "SELECT id FROM subjects WHERE profile_id=? AND name=?",
                            (profile_id, subject_name)).fetchone()
                        subject_map[subject_name] = row["id"]
                for q in QUARTERS:
                    for subject_name, entries in student.get("grades", {}).get(q, {}).items():
                        sid = subject_map.get(subject_name)
                        if not sid:
                            continue
                        for entry in entries:
                            value = entry.get("value") if isinstance(entry, dict) else entry
                            try:
                                val = int(value)
                                if val not in (2, 3, 4, 5):
                                    continue
                                old_date = entry.get("date", "") if isinstance(entry, dict) else ""
                                parsed = None
                                for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
                                    try:
                                        parsed = datetime.strptime(old_date, fmt).date()
                                        break
                                    except Exception:
                                        pass
                                if parsed is None:
                                    parsed = date.today()
                                self.add_grade(profile_id, sid, q, val, parsed.isoformat(),
                                               "Обычная",
                                               entry.get("note", "") if isinstance(entry, dict) else "")
                            except Exception:
                                continue
                    for subject_name, value in student.get("finals", {}).get(q, {}).items():
                        sid = subject_map.get(subject_name)
                        if sid:
                            try:
                                self.set_final(profile_id, sid, q, int(value))
                            except Exception:
                                pass
                for day_index, day_name in enumerate(DAYS):
                    for lesson in student.get("schedule", {}).get(day_name, []):
                        sid = subject_map.get(lesson.get("subject"))
                        if sid:
                            self.add_lesson(profile_id, day_index,
                                            lesson.get("time", ""), sid,
                                            lesson.get("room", ""))
                for event in student.get("events", []):
                    try:
                        event_day = event.get("date", date.today().isoformat())
                        self.add_event(profile_id, event.get("title", "Событие"),
                                       event_day, event.get("description", ""),
                                       "Событие")
                    except Exception:
                        pass
            self.set_setting("legacy_imported", "1")
        except Exception as exc:
            print("Импорт старого JSON не выполнен:", exc)

    def close(self):
        self.conn.close()


class Panel(BoxLayout):
    def __init__(self, fill=CARD, radius=18, **kwargs):
        super().__init__(**kwargs)
        self.fill = color(fill)
        self.radius = dp(radius)
        with self.canvas.before:
            self._color = Color(*self.fill)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size,
                                          radius=[self.radius])
        self.bind(pos=self.sync, size=self.sync)

    def sync(self, *_):
        self._rect.pos = self.pos
        self._rect.size = self.size


class DiaryButton(Button):
    def __init__(self, fill=ACCENT, text_color=WHITE, height=46, **kwargs):
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(height))
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_down", "")
        kwargs.setdefault("background_color", (0, 0, 0, 0))
        kwargs.setdefault("color", color(text_color))
        kwargs.setdefault("font_size", sp(14))
        kwargs.setdefault("bold", True)
        super().__init__(**kwargs)
        self.fill = color(fill)
        with self.canvas.before:
            self._c = Color(*self.fill)
            self._r = RoundedRectangle(pos=self.pos, size=self.size,
                                        radius=[dp(14)])
        self.bind(pos=self.sync, size=self.sync, disabled=self.sync_disabled)
        self.sync()

    def sync(self, *_):
        self._r.pos = self.pos
        self._r.size = self.size

    def sync_disabled(self, *_):
        self._c.rgba = color("#303B52") if self.disabled else self.fill


class Txt(Label):
    def __init__(self, text="", tint=WHITE, size=14, bold=False,
                 align="left", height=None, **kwargs):
        kwargs.setdefault("text", text)
        kwargs.setdefault("color", color(tint))
        kwargs.setdefault("font_size", sp(size))
        kwargs.setdefault("bold", bold)
        kwargs.setdefault("halign", align)
        kwargs.setdefault("valign", "middle")
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(height or max(26, size * 1.7)))
        super().__init__(**kwargs)
        self.bind(size=self.sync_text)
        self.sync_text()

    def sync_text(self, *_):
        self.text_size = (max(0, self.width), None)


class Entry(TextInput):
    def __init__(self, hint="", **kwargs):
        kwargs.setdefault("hint_text", hint)
        kwargs.setdefault("multiline", False)
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(48))
        kwargs.setdefault("padding", [dp(13), dp(12), dp(13), dp(9)])
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_active", "")
        kwargs.setdefault("background_color", color(CARD2))
        kwargs.setdefault("foreground_color", color(WHITE))
        kwargs.setdefault("hint_text_color", color(MUTED))
        kwargs.setdefault("cursor_color", color(MINT))
        kwargs.setdefault("font_size", sp(15))
        super().__init__(**kwargs)


class Drop(Spinner):
    def __init__(self, **kwargs):
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(47))
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_color", color(CARD2))
        kwargs.setdefault("color", color(WHITE))
        kwargs.setdefault("font_size", sp(14))
        super().__init__(**kwargs)


class ScrollBody(ScrollView):
    def __init__(self, **kwargs):
        super().__init__(do_scroll_x=False, bar_width=dp(3),
                         scroll_type=["bars", "content"], **kwargs)
        self.body = BoxLayout(orientation="vertical", spacing=dp(11),
                              padding=[0, dp(2), 0, dp(14)],
                              size_hint_y=None)
        self.body.bind(minimum_height=self.body.setter("height"))
        self.add_widget(self.body)


class DiaryPro(App):
    # При запуске доступен просмотр; редактирование открывается после PIN.
    READ_ONLY_MODE = True
    ADMIN_PIN = "63111488"

    def build(self):
        self.read_only = bool(self.READ_ONLY_MODE)
        self.title = "Дневник"
        # Android stores writable app data in a private directory. The APK's
        # installation directory is not a safe place for SQLite or backups.
        if platform == "android":
            global APP_DIR, DB_FILE, OLD_JSON, BACKUP_FILE
            old_app_dir = APP_DIR
            APP_DIR = self.user_data_dir
            os.makedirs(APP_DIR, exist_ok=True)
            DB_FILE = os.path.join(APP_DIR, "diary_pro_v3.db")
            OLD_JSON = os.path.join(APP_DIR, "diary_pro_data.json")
            BACKUP_FILE = os.path.join(APP_DIR, "diary_pro_backup.db")
            # Preserve a database beside the script when migrating from a
            # writable Python environment, if such a file is present.
            old_db = os.path.join(old_app_dir, "diary_pro_v3.db")
            if old_db != DB_FILE and os.path.isfile(old_db) and not os.path.exists(DB_FILE):
                try:
                    shutil.copy2(old_db, DB_FILE)
                except OSError:
                    pass
            old_json = os.path.join(old_app_dir, "diary_pro_data.json")
            if old_json != OLD_JSON and os.path.isfile(old_json) and not os.path.exists(OLD_JSON):
                try:
                    shutil.copy2(old_json, OLD_JSON)
                except OSError:
                    pass
        self.db = Database(DB_FILE)
        Window.clearcolor = color(BG)
        Window.softinput_mode = "below_target"
        self.active_profile = int(self.db.get_setting("active_profile", "1"))
        self.current_quarter = self.db.get_setting("quarter", QUARTERS[1])
        if self.current_quarter not in QUARTERS:
            self.current_quarter = QUARTERS[1]
        self.scale = float(self.db.get_setting("scale", "1.0"))
        self.selected_day = date.today()
        self.calendar_month = date.today().replace(day=1)
        self.editing_grade_id = None
        self.sm = ScreenManager(transition=SlideTransition(duration=0.12))
        for name in ("home", "diary", "calendar", "updates", "marks", "finals", "settings", "about"):
            self.sm.add_widget(Screen(name=name))
        # Ленивый рендер: при старте строим только главный экран.
        self.refresh_page("home")
        return self.sm

    def dpv(self, value):
        return dp(value * self.scale)

    def spv(self, value):
        return sp(value * self.scale)

    def profile(self):
        row = self.db.profile(self.active_profile)
        return row["name"] if row else "Ученик"

    def subjects(self):
        return self.db.subjects(self.active_profile)

    def subject_id_by_name(self, name):
        for row in self.subjects():
            if row["name"] == name:
                return row["id"]
        return None

    def show_message(self, title, message):
        layout = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(12))
        layout.add_widget(Txt(text=message, tint=WHITE, size=14))
        close = DiaryButton(text="Понятно")
        layout.add_widget(close)
        popup = Popup(title=title, content=layout, size_hint=(0.88, None),
                      height=dp(205))
        close.bind(on_release=popup.dismiss)
        popup.open()

    def confirm(self, title, message, action):
        layout = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(12))
        layout.add_widget(Txt(text=message, tint=WHITE, size=14))
        row = BoxLayout(size_hint_y=None, height=dp(45), spacing=dp(8))
        yes = DiaryButton(text="Удалить", fill=RED)
        no = DiaryButton(text="Отмена", fill=CARD2)
        row.add_widget(yes)
        row.add_widget(no)
        layout.add_widget(row)
        popup = Popup(title=title, content=layout, size_hint=(0.9, None),
                      height=dp(205))
        yes.bind(on_release=lambda *_: (popup.dismiss(), action()))
        no.bind(on_release=popup.dismiss)
        popup.open()

    def shell(self, page, title, subtitle=""):
        screen = self.sm.get_screen(page)
        screen.clear_widgets()
        root = BoxLayout(orientation="vertical",
                         padding=[dp(12), dp(10), dp(12), dp(8)],
                         spacing=dp(7))
        header = BoxLayout(orientation="vertical", size_hint_y=None,
                           height=dp(91), spacing=dp(5))
        title_row = BoxLayout(orientation="horizontal", size_hint_y=None,
                              height=dp(43), spacing=dp(8))
        title_row.add_widget(Txt(text=title, tint=WHITE, size=23, bold=True,
                                 height=dp(42)))
        title_row.add_widget(Widget())
        menu_btn = DiaryButton(text="☰", fill=ACCENT, text_color="#FFFFFF",
                               size_hint_x=None, width=dp(52), height=dp(46),
                               font_size=sp(32))
        menu_btn.bind(on_release=self.open_app_menu)
        title_row.add_widget(menu_btn)
        header.add_widget(title_row)

        profile_row = BoxLayout(orientation="horizontal", size_hint_y=None,
                                height=dp(38), spacing=dp(6))
        profile_btn = DiaryButton(text="Профиль: " + self.profile() + "  ▾",
                                  fill=CARD2, text_color=WHITE, height=dp(36),
                                  font_size=sp(12))
        if len(self.db.profiles()) > 1:
            profile_btn.bind(on_release=self.open_profile_switcher)
        else:
            profile_btn.disabled = True
        profile_row.add_widget(profile_btn)
        if subtitle:
            profile_row.add_widget(Txt(text=subtitle, tint=MUTED, size=9,
                                       align="right", height=dp(34)))
        header.add_widget(profile_row)
        root.add_widget(header)
        scroll = ScrollBody()
        root.add_widget(scroll)
        screen.add_widget(root)
        return scroll.body

    def open_profile_switcher(self, *_):
        rows = self.db.profiles()
        if len(rows) < 2:
            self.show_message("Профили", "Для переключения нужен второй профиль ученика.")
            return
        content = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        content.add_widget(Txt(text="Выберите профиль",
                               tint=WHITE, size=13, bold=True))
        popup = Popup(title="Смена профиля", content=content,
                      size_hint=(0.88, None), height=dp(190 + 48 * len(rows)))
        for item in rows:
            btn = DiaryButton(
                text=("✓ " if item["id"] == self.active_profile else "") + item["name"],
                fill=ACCENT if item["id"] == self.active_profile else CARD2,
                height=42)
            btn.bind(on_release=lambda _b, pid=item["id"]:
                     (popup.dismiss(), self.switch_profile(pid)))
            content.add_widget(btn)
        close = DiaryButton(text="Закрыть", fill=BG, height=38)
        close.bind(on_release=popup.dismiss)
        content.add_widget(close)
        popup.open()

    def open_admin_pin(self, *_):
        if not self.read_only:
            return
        content = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(10))
        content.add_widget(Txt(text="Введите PIN-код для полного доступа",
                               tint=WHITE, size=13))
        pin_entry = Entry("PIN-код")
        pin_entry.password = True
        pin_entry.input_filter = "int"
        content.add_widget(pin_entry)
        buttons = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        enter = DiaryButton(text="Открыть", fill=ACCENT)
        cancel = DiaryButton(text="Отмена", fill=CARD2)
        buttons.add_widget(enter)
        buttons.add_widget(cancel)
        content.add_widget(buttons)
        popup = Popup(title="Полный доступ", content=content,
                      size_hint=(0.9, None), height=dp(205),
                      auto_dismiss=False)
        def check_pin(*_args):
            if pin_entry.text == self.ADMIN_PIN:
                popup.dismiss()
                self.read_only = False
                self.refresh_all()
                self.sm.current = "home"
            else:
                pin_entry.text = ""
                self.show_message("Неверный PIN", "Попробуйте ещё раз.")
        enter.bind(on_release=check_pin)
        pin_entry.bind(on_text_validate=check_pin)
        cancel.bind(on_release=popup.dismiss)
        popup.open()

    def open_app_menu(self, *_):
        content = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(6))
        content.add_widget(Txt(text=self.profile(), tint=WHITE, size=15, bold=True))
        items = [("Главная", "home"), ("Расписание и оценки", "calendar"),
                 ("Средние баллы", "diary"), ("Обновления", "updates"),
                 ("Итоги", "finals"), ("О программе", "about")]
        if not self.read_only:
            items.extend([("Отметки", "marks"), ("Настройки", "settings")])
        popup = Popup(title="Меню", content=content,
                      size_hint=(0.86, None), height=dp(150 + 46 * len(items) +
                      (48 if len(self.db.profiles()) > 1 else 0)))
        for label, page in items:
            btn = DiaryButton(text=label, fill=CARD2, height=40)
            btn.bind(on_release=lambda _b, p=page:
                     (popup.dismiss(), self.go(p)))
            content.add_widget(btn)
        if len(self.db.profiles()) > 1:
            switch = DiaryButton(text="Сменить профиль", fill="#302020",
                                 text_color=ACCENT, height=40)
            switch.bind(on_release=lambda *_:
                        (popup.dismiss(), self.open_profile_switcher()))
            content.add_widget(switch)
        close = DiaryButton(text="Закрыть", fill=BG, height=36)
        close.bind(on_release=popup.dismiss)
        content.add_widget(close)
        popup.open()

    def go(self, page):
        # Дополнительная защита: скрытая вкладка настроек недоступна
        # даже при прямом вызове перехода.
        if self.read_only and page == "settings":
            return
        self.refresh_page(page)
        self.sm.current = page

    def refresh_all(self):
        # Не пересоздаём все тяжёлые экраны после каждого изменения.
        current = self.sm.current if hasattr(self, "sm") else "home"
        self.refresh_page(current)
        if current != "home":
            self.refresh_page("home")

    def refresh_page(self, page):
        if page == "home":
            self.page_home()
        elif page == "diary":
            self.page_diary()
        elif page == "calendar":
            self.page_calendar()
        elif page == "updates":
            self.page_updates()
        elif page == "settings":
            self.page_settings()
        elif page == "marks":
            self.page_marks()
        elif page == "finals":
            self.page_finals()
        elif page == "about":
            self.page_about()

    def card(self, parent, title=None, tint=MUTED):
        panel = Panel(orientation="vertical", padding=dp(13), spacing=dp(8),
                      size_hint_y=None)
        panel.bind(minimum_height=panel.setter("height"))
        if title:
            panel.add_widget(Txt(text=title, tint=tint, size=12, bold=True))
        parent.add_widget(panel)
        return panel

    def average_text(self, value):
        return "—" if value is None else f"{value:.2f}".rstrip("0").rstrip(".")

    def page_home(self):
        body = self.shell("home", "Дневник Pro",
                          self.profile() + "  ·  " + date.today().strftime("%d.%m.%Y"))
        avg, count = self.db.average(self.active_profile, self.current_quarter)
        top = self.card(body, "ТЕКУЩАЯ ЧЕТВЕРТЬ", ACCENT)
        top.add_widget(Txt(text=self.current_quarter, tint=WHITE, size=19, bold=True))
        stats = GridLayout(cols=2, spacing=dp(8), size_hint_y=None, height=dp(78))
        for value, label, tint in [
            (self.average_text(avg), "Средний балл", MINT),
            (str(count), "Оценок получено", ACCENT)
        ]:
            cell = BoxLayout(orientation="vertical")
            cell.add_widget(Txt(text=value, tint=tint, size=25, bold=True, align="center"))
            cell.add_widget(Txt(text=label, tint=MUTED, size=10, align="center"))
            stats.add_widget(cell)
        top.add_widget(stats)

        qcard = self.card(body, "ИТОГИ ЧЕТВЕРТЕЙ")
        for quarter in QUARTERS:
            qavg, qcount = self.db.average(self.active_profile, quarter)
            row = BoxLayout(size_hint_y=None, height=dp(30), spacing=dp(5))
            row.add_widget(Txt(text=quarter, tint=WHITE, size=12))
            row.add_widget(Txt(text="Средний: " + self.average_text(qavg),
                               tint=MINT, size=11, align="right"))
            qcard.add_widget(row)

        today_card = self.card(body, "РАСПИСАНИЕ НА СЕГОДНЯ", ACCENT)
        today_status = self.school_day_status(date.today())
        lessons = (self.db.lessons(self.active_profile, date.today().weekday())
                   if today_status == "Учебный день" else [])
        if lessons:
            for lesson in lessons:
                row = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(7))
                row.add_widget(Txt(text=lesson["lesson_time"] or "—",
                                   tint=MINT, size=11, bold=True))
                row.add_widget(Txt(text=lesson["subject_name"], tint=WHITE, size=12))
                row.add_widget(Txt(text=lesson["room"], tint=MUTED, size=10,
                                   align="right"))
                today_card.add_widget(row)
        else:
            today_card.add_widget(Txt(text="Расписание на этот день не заполнено.",
                                      tint=MUTED, size=12))

        events_card = self.card(body, "БЛИЖАЙШИЕ СОБЫТИЯ", GOLD)
        events = [e for e in self.db.events(self.active_profile)
                  if e["event_date"] >= date.today().isoformat()]
        for event in events[:4]:
            events_card.add_widget(Txt(
                text=date_ru(event["event_date"]) + "  ·  " + event["title"],
                tint=WHITE, size=12))
        if not events:
            events_card.add_widget(Txt(text="Пока нет запланированных событий.",
                                       tint=MUTED, size=11))

    def page_diary(self):
        body = self.shell("diary", "Средние баллы",
                          "История оценок · можно выбрать прошлые четверти")
        controls = self.card(body, "ФИЛЬТРЫ")
        qdrop = Drop(text=self.current_quarter, values=QUARTERS)
        subject_names = ["Все предметы"] + [s["name"] for s in self.subjects()]
        sdrop = Drop(text="Все предметы", values=subject_names)
        controls.add_widget(qdrop)
        controls.add_widget(sdrop)
        summary = self.card(body, "СРЕДНИЙ БАЛЛ ПО ПРЕДМЕТАМ")
        quarter_summary = self.card(body, "ИТОГИ ЧЕТВЕРТИ", GOLD)
        def draw(*_):
            q = qdrop.text
            sid = self.subject_id_by_name(sdrop.text) if sdrop.text != "Все предметы" else None
            summary.clear_widgets()
            summary.add_widget(Txt(text="СРЕДНИЙ БАЛЛ ПО ПРЕДМЕТАМ", tint=MUTED,
                                   size=12, bold=True))
            if sid:
                selected = [s for s in self.subjects() if s["id"] == sid]
                avg, amount = self.db.average(self.active_profile, q, sid)
                if selected and amount:
                    stat_rows = [(selected[0]["name"], avg, amount)]
                else:
                    stat_rows = []
            else:
                stat_rows = [(item["name"], item["avg"], item["amount"])
                             for item in self.db.subject_averages(self.active_profile, q)
                             if item["amount"]]
            if not stat_rows:
                summary.add_widget(Txt(text="В этой четверти пока нет числовых оценок.",
                                       tint=MUTED, size=11))
            for subject_name, subject_avg, amount in stat_rows:
                stat = BoxLayout(orientation="horizontal", size_hint_y=None,
                                 height=dp(35), spacing=dp(8))
                stat.add_widget(Txt(text=subject_name, tint=WHITE, size=11,
                                    bold=True))
                stat.add_widget(Txt(text=f"{self.average_text(subject_avg)}  ·  {amount} оценок",
                                    tint=MINT, size=12, bold=True, align="right"))
                summary.add_widget(stat)
            quarter_summary.clear_widgets()
            quarter_summary.add_widget(Txt(text="ИТОГИ ЧЕТВЕРТИ", tint=GOLD,
                                           size=12, bold=True))
            finals = self.db.conn.execute("""
                SELECT f.value,s.name FROM finals f JOIN subjects s ON s.id=f.subject_id
                WHERE f.profile_id=? AND f.quarter=? ORDER BY s.sort_order, s.name
            """, (self.active_profile, q)).fetchall()
            if not finals:
                quarter_summary.add_widget(Txt(
                    text="Итоговые оценки пока не выставлены.", tint=MUTED, size=11))
            for final in finals:
                quarter_summary.add_widget(Txt(
                    text=f'{final["name"]}: {final["value"]}',
                    tint=grade_color(final["value"]), size=12, bold=True))
        qdrop.bind(text=draw)
        sdrop.bind(text=draw)
        draw()

    def grade_editor_popup(self, grade=None, preset_date=None, preset_subject=None, return_page="diary"):
        if self.read_only:
            return
        editing = grade is not None
        check_date = (grade["grade_date"] if editing else
                      preset_date.isoformat() if preset_date else None)
        if check_date and self.db.is_day_locked(self.active_profile, check_date):
            self.show_message("День сохранён", "Оценки за этот день заблокированы.")
            return
        subjects = self.subjects()
        if not subjects:
            self.show_message("Нет предметов", "Сначала добавь предмет в Настройках.")
            return
        content = BoxLayout(orientation="vertical", padding=dp(13), spacing=dp(8))
        subject_names = [s["name"] for s in subjects]
        current_subject = grade["subject_name"] if editing else (preset_subject or "— Выбери предмет —")
        subject = Drop(text=current_subject, values=subject_names)
        quarter = Drop(text=grade["quarter"] if editing else self.current_quarter,
                       values=QUARTERS)
        stored_value = str(grade["value"]).strip().upper() if editing else "5"
        shown_value = "N" if stored_value in ("Н", "N") else stored_value
        value = Drop(text=shown_value, values=GRADE_ENTRY_VALUES)
        gtype = Drop(text=grade["grade_type"] if editing else "Обычная",
                     values=GRADE_TYPES)
        day = Entry("Дата ГГГГ-ММ-ДД")
        day.text = grade["grade_date"] if editing else (preset_date.isoformat() if preset_date else date.today().isoformat())
        note = Entry("Комментарий / тема (необязательно)")
        note.text = grade["note"] if editing else ""
        for label, widget in [("ПРЕДМЕТ — ОБЯЗАТЕЛЬНО ВЫБРАТЬ", subject),
                              ("Четверть", quarter),
                              ("Оценка", value), ("Тип работы", gtype),
                              ("Дата — можно поставить прошлую", day),
                              ("Комментарий", note)]:
            content.add_widget(Txt(text=label, tint=MUTED, size=10, height=dp(20)))
            content.add_widget(widget)
        buttons = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        save = DiaryButton(text="Сохранить")
        cancel = DiaryButton(text="Отмена", fill=CARD2)
        buttons.add_widget(save)
        buttons.add_widget(cancel)
        content.add_widget(buttons)
        popup = Popup(title="Изменить оценку" if editing else "Новая оценка",
                      content=content, size_hint=(0.94, None), height=dp(510))
        def commit(*_):
            sid = self.subject_id_by_name(subject.text)
            try:
                if not sid:
                    raise ValueError("Сначала выбери конкретный предмет. Оценка без предмета не будет сохранена.")
                stored_value = "Н" if value.text.strip().upper() == "N" else value.text
                if editing:
                    self.db.update_grade(grade["id"], sid, quarter.text,
                                         stored_value, day.text.strip(),
                                         gtype.text, note.text)
                else:
                    self.db.add_grade(self.active_profile, sid, quarter.text,
                                      stored_value, day.text.strip(),
                                      gtype.text, note.text)
                popup.dismiss()
                self.refresh_all()
                self.refresh_page(return_page)
                self.sm.current = return_page
            except Exception as exc:
                self.show_message("Не удалось сохранить", str(exc))
        save.bind(on_release=commit)
        cancel.bind(on_release=popup.dismiss)
        popup.open()

    def open_grade_editor(self, grade):
        if self.read_only:
            return
        self.grade_editor_popup(grade)

    def delete_grade(self, grade_id):
        if self.read_only:
            return
        def perform_delete():
            try:
                self.db.delete_grade(grade_id)
                self.refresh_all()
            except Exception as exc:
                self.show_message("Нельзя удалить оценку", str(exc))
        self.confirm("Удалить оценку?", "Эта запись будет удалена из истории.",
                     perform_delete)

    def page_calendar(self):
        body = self.shell("calendar", "Календарь",
                          "Расписание, оценки и события — в одном месте")
        panel = self.card(body, "КАЛЕНДАРЬ")
        head = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(5))
        prev = DiaryButton(text="‹", fill=CARD2, size_hint_x=None, width=dp(45))
        title = Txt(text="", tint=WHITE, size=15, bold=True, align="center")
        nxt = DiaryButton(text="›", fill=CARD2, size_hint_x=None, width=dp(45))
        head.add_widget(prev); head.add_widget(title); head.add_widget(nxt)
        panel.add_widget(head)
        grid = GridLayout(cols=7, spacing=dp(3), size_hint_y=None, height=dp(245))
        panel.add_widget(grid)
        panel.add_widget(Txt(
            text="Сб и Вс — выходные · тёмно-золотые даты — каникулы",
            tint=MUTED, size=9, height=dp(22)))

        selected = self.card(body, "ВЫБРАННЫЙ ДЕНЬ", MINT)
        selected_label = Txt(text="", tint=WHITE, size=14, bold=True)
        selected.add_widget(selected_label)

        schedule_panel = self.card(body, "РАСПИСАНИЕ И ОЦЕНКИ", ACCENT)
        events_panel = self.card(body, "СОБЫТИЯ")

        def draw_day_details():
            schedule_panel.clear_widgets()
            weekday = self.selected_day.weekday()
            day_status = self.school_day_status(self.selected_day)
            is_school_day = day_status == "Учебный день"
            lessons = (self.db.lessons(self.active_profile, weekday)
                       if is_school_day else [])
            all_grades = self.db.grades(self.active_profile)
            day_grades = ([g for g in all_grades
                           if g["grade_date"] == self.selected_day.isoformat()]
                          if is_school_day else [])
            grades_by_subject = {}
            for grade in day_grades:
                grades_by_subject.setdefault(grade["subject_id"], []).append(grade)

            selected_label.text = (DAYS[weekday] + ", " +
                                   self.selected_day.strftime("%d.%m.%Y") +
                                   " · " + day_status.upper())
            if not is_school_day:
                schedule_panel.add_widget(Txt(
                    text=("Выходной день. Уроков и оценок в расписании нет."
                          if day_status == "Выходной" else
                          "Каникулы. Учебных занятий и оценок в расписании нет."),
                    tint=GOLD if day_status == "Каникулы" else MUTED, size=11))
            elif not lessons:
                schedule_panel.add_widget(Txt(
                    text="На этот день недели расписание не задано.",
                    tint=MUTED, size=11))
            all_homework = self.db.homework(self.active_profile)
            day_iso = self.selected_day.isoformat()
            day_locked = self.db.is_day_locked(self.active_profile, day_iso)

            def open_inline_homework(container, lesson, existing=None):
                # Редактор находится прямо внутри карточки урока календаря.
                editor = Panel(orientation="vertical", padding=dp(9),
                               spacing=dp(6), size_hint_y=None, fill=CARD2)
                editor.bind(minimum_height=editor.setter("height"))
                editor.add_widget(Txt(
                    text="ДОМАШНЯЯ РАБОТА · " + lesson["subject_name"],
                    tint=GOLD, size=10, bold=True))
                title_input = Entry("Кратко: упражнение, параграф, тема")
                content_input = TextInput(
                    hint_text="Напиши домашнее задание...",
                    text=(existing["content"] or "") if existing else "",
                    multiline=True, size_hint_y=None, height=dp(115),
                    padding=[dp(10), dp(9), dp(10), dp(9)],
                    background_normal="", background_active="",
                    background_color=color(SURFACE), foreground_color=color(WHITE),
                    hint_text_color=color(MUTED), cursor_color=color(MINT),
                    font_size=sp(13))
                if existing:
                    title_input.text = existing["title"] or ""
                editor.add_widget(title_input)
                editor.add_widget(content_input)
                buttons = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(6))
                save = DiaryButton(text="Сохранить", fill=ACCENT)
                cancel = DiaryButton(text="Отмена", fill=CARD)
                buttons.add_widget(save)
                if existing:
                    remove = DiaryButton(text="Удалить", fill="#63394B")
                    buttons.add_widget(remove)
                    remove.bind(on_release=lambda *_ , item=existing:
                        self.confirm("Удалить домашку?", "Удалить это задание?",
                            lambda: (self.db.delete_homework(item["id"], self.active_profile),
                                     self.refresh_page("calendar"))))
                buttons.add_widget(cancel)
                editor.add_widget(buttons)
                container.add_widget(editor)

                def save_inline(*_):
                    try:
                        heading = title_input.text.strip() or "Домашнее задание"
                        if existing:
                            self.db.update_homework(
                                existing["id"], self.active_profile,
                                lesson["subject_name"], heading,
                                content_input.text, day_iso)
                        else:
                            self.db.add_homework(
                                self.active_profile, lesson["subject_name"],
                                heading, content_input.text, day_iso)
                        self.refresh_page("calendar")
                    except Exception as exc:
                        self.show_message("Домашняя работа", str(exc))
                save.bind(on_release=save_inline)
                cancel.bind(on_release=lambda *_: self.refresh_page("calendar"))

            for index, lesson in enumerate(lessons, 1):
                lesson_box = Panel(orientation="vertical", padding=dp(7),
                                   spacing=dp(4), size_hint_y=None, fill=CARD)
                lesson_box.bind(minimum_height=lesson_box.setter("height"))
                row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(7))
                row.add_widget(Txt(text=f'{index}. {lesson["lesson_time"] or "—"}',
                                   tint=MUTED, size=10, width=dp(54),
                                   size_hint_x=None))
                info = BoxLayout(orientation="vertical", spacing=dp(1))
                info.add_widget(Txt(text=lesson["subject_name"],
                                    tint=WHITE, size=12, bold=True))
                if lesson["room"]:
                    info.add_widget(Txt(text="Кабинет " + str(lesson["room"]),
                                        tint=MUTED, size=9))
                row.add_widget(info)
                subject_grades = grades_by_subject.get(lesson["subject_id"], [])
                if subject_grades:
                    marks_box = BoxLayout(size_hint_x=None, width=dp(65), spacing=dp(4))
                    for g in subject_grades:
                        marks_box.add_widget(Txt(
                            text=grade_display(g["value"]), tint=grade_color(g["value"]),
                            size=16, bold=True, align="center"))
                    row.add_widget(marks_box)
                lesson_box.add_widget(row)

                lesson_homework = [h for h in all_homework
                    if h["due_date"] == day_iso and h["subject"] == lesson["subject_name"]]
                for task in lesson_homework:
                    task_line = BoxLayout(orientation="horizontal", size_hint_y=None,
                                          height=dp(30), spacing=dp(5))
                    task_line.bind(minimum_height=task_line.setter("height"))
                    task_line.add_widget(Txt(text="⌂", tint=GOLD, size=15,
                                             width=dp(22), size_hint_x=None))
                    task_text = (task["title"] or "Домашнее задание")
                    if task["content"]:
                        task_text += "\n" + task["content"]
                    # Длинный текст переносится на новые строки, а карточка урока
                    # автоматически увеличивается по фактической высоте текста.
                    task_label = Txt(text=task_text, tint=MUTED, size=11,
                                     height=dp(30), size_hint_y=None)
                    task_label.bind(texture_size=lambda widget, measured:
                                    setattr(widget, "height", measured[1] + dp(8)))
                    task_line.add_widget(task_label)
                    lesson_box.add_widget(task_line)

                actions = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(6))
                if not day_locked and not self.read_only:
                    add = DiaryButton(text="Оценка", fill=CARD2,
                                      size_hint_x=None, width=dp(74), height=32)
                    add.bind(on_release=lambda _b, subj=lesson["subject_name"]:
                             self.grade_editor_popup(preset_date=self.selected_day,
                                                     preset_subject=subj,
                                                     return_page="calendar"))
                    actions.add_widget(add)
                if not self.read_only:
                    hw_btn = DiaryButton(text="⌂ Домашка", fill=GOLD,
                                         text_color=BG, size_hint_x=None,
                                         width=dp(105), height=32)
                    hw_btn.bind(on_release=lambda _b, box=lesson_box, les=lesson,
                                existing=(lesson_homework[0] if lesson_homework else None):
                                open_inline_homework(box, les, existing))
                    actions.add_widget(hw_btn)
                if actions.children:
                    lesson_box.add_widget(actions)
                schedule_panel.add_widget(lesson_box)

            scheduled_ids = {lesson["subject_id"] for lesson in lessons}
            other_grades = [g for g in day_grades if g["subject_id"] not in scheduled_ids]
            if other_grades:
                schedule_panel.add_widget(Txt(text="ОЦЕНКИ ПО ДРУГИМ ПРЕДМЕТАМ",
                                              tint=MUTED, size=10, bold=True))
                for grade in other_grades:
                    schedule_panel.add_widget(Txt(
                        text=f'{grade["subject_name"]}: {grade_display(grade["value"])} · {grade["grade_type"]}',
                        tint=grade_color(grade["value"]), size=11))
            # В полном режиме можно исправлять и удалять оценки выбранного дня.
            if day_grades and not self.read_only:
                schedule_panel.add_widget(Txt(
                    text="ИЗМЕНИТЬ ИЛИ УДАЛИТЬ ОЦЕНКУ",
                    tint=GOLD, size=10, bold=True))
                for grade in day_grades:
                    grade_row = BoxLayout(
                        size_hint_y=None, height=dp(38), spacing=dp(5))
                    grade_row.add_widget(Txt(
                        text=f'{grade["subject_name"]}: {grade_display(grade["value"])}',
                        tint=grade_color(grade["value"]), size=11))
                    edit_btn = DiaryButton(
                        text="Изменить", fill=ACCENT,
                        size_hint_x=None, width=dp(83), height=32)
                    edit_btn.disabled = day_locked
                    edit_btn.bind(
                        on_release=lambda _b, item=grade:
                        self.grade_editor_popup(item, return_page="calendar"))
                    delete_btn = DiaryButton(
                        text="Удалить", fill="#63394B",
                        size_hint_x=None, width=dp(76), height=32)
                    delete_btn.disabled = day_locked
                    delete_btn.bind(
                        on_release=lambda _b, gid=grade["id"]:
                        self.delete_grade(gid))
                    grade_row.add_widget(edit_btn)
                    grade_row.add_widget(delete_btn)
                    schedule_panel.add_widget(grade_row)

            numeric_day_grades = [g for g in day_grades
                                  if str(g["value"]).strip() in ("2", "3", "4", "5")]
            if numeric_day_grades:
                schedule_panel.add_widget(Txt(
                    text=f'Всего оценок за день: {len(numeric_day_grades)}',
                    tint=MINT, size=10))
            day_iso = self.selected_day.isoformat()
            day_locked = self.db.is_day_locked(self.active_profile, day_iso)
            if not self.read_only and day_locked:
                unlock_day = DiaryButton(
                    text="🔓 Разблокировать день для исправления оценок",
                    fill=GOLD, text_color=BG, height=43)

                def unlock_selected_day(*_):
                    self.db.unlock_day(self.active_profile, day_iso)
                    self.refresh_page("calendar")

                unlock_day.bind(on_release=unlock_selected_day)
                schedule_panel.add_widget(unlock_day)
            elif not self.read_only:
                save_day = DiaryButton(
                    text="✓ Сохранить день и заблокировать оценки",
                    fill=MINT, height=43)

                def save_selected_day(*_):
                    self.db.lock_day(self.active_profile,
                                     self.selected_day.isoformat())
                    self.refresh_page("calendar")

                save_day.bind(on_release=save_selected_day)
                schedule_panel.add_widget(save_day)

            events_panel.clear_widgets()
            events_panel.add_widget(Txt(text="СОБЫТИЯ", tint=MUTED, size=12, bold=True))
            items = self.db.events(self.active_profile, self.selected_day.isoformat())
            if not items:
                events_panel.add_widget(Txt(text="На эту дату событий нет.",
                                            tint=MUTED, size=11))
            for event in items:
                row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(5))
                row.add_widget(Txt(text=event["title"] + " · " + event["event_type"],
                                   tint=WHITE, size=11))
                if not self.read_only:
                    delete = DiaryButton(text="×", fill="#63394B",
                                          size_hint_x=None, width=dp(38), height=32)
                    delete.bind(on_release=lambda _b, eid=event["id"]:
                                self.confirm("Удалить событие?", "Удалить запись?",
                                             lambda: (self.db.delete_event(eid),
                                                      self.refresh_page("calendar"))))
                    row.add_widget(delete)
                events_panel.add_widget(row)


        def render():
            grid.clear_widgets()
            title.text = MONTHS[self.calendar_month.month - 1] + " " + str(self.calendar_month.year)
            for dayname in SHORT_DAYS:
                grid.add_widget(Txt(text=dayname, tint=MUTED, size=9,
                                    align="center", height=dp(23)))
            for week in calendar.Calendar(firstweekday=0).monthdayscalendar(
                    self.calendar_month.year, self.calendar_month.month):
                for number in week:
                    if not number:
                        grid.add_widget(Widget())
                        continue
                    d = date(self.calendar_month.year, self.calendar_month.month, number)
                    is_selected = d == self.selected_day
                    is_today = d == date.today()
                    status = self.school_day_status(d)
                    day_fill = (ACCENT if is_selected else
                                "#493A24" if status == "Каникулы" else
                                "#292930" if status == "Выходной" else
                                CARD2 if is_today else SURFACE)
                    btn = DiaryButton(text=str(number),
                                       fill=day_fill,
                                       text_color=(GOLD if status == "Каникулы" and not is_selected
                                                   else MUTED if status == "Выходной" and not is_selected
                                                   else WHITE),
                                       height=31, font_size=sp(10))
                    btn.bind(on_release=lambda _b, chosen=d: choose_day(chosen))
                    grid.add_widget(btn)
            draw_day_details()

        def choose_day(chosen):
            self.selected_day = chosen
            render()

        def move(delta):
            month = self.calendar_month.month + delta
            year = self.calendar_month.year
            if month == 0:
                month, year = 12, year - 1
            elif month == 13:
                month, year = 1, year + 1
            self.calendar_month = date(year, month, 1)
            render()

        prev.bind(on_release=lambda *_: move(-1))
        nxt.bind(on_release=lambda *_: move(1))
        render()

    # Домашняя работа редактируется прямо в карточке урока календаря.

    @staticmethod
    def school_day_status(day):
        """Возвращает тип дня: учебный, выходной или каникулы.

        Каникулы ежегодные: 24.10–08.11 и 30.12–10.01.
        """
        if day.weekday() >= 5:
            return "Выходной"
        md = (day.month, day.day)
        if (10, 24) <= md <= (11, 8):
            return "Каникулы"
        if md >= (12, 30) or md <= (1, 10):
            return "Каникулы"
        return "Учебный день"

    def page_updates(self):
        body = self.shell("updates", "Обновления",
                          "Последние оценки и школьные события")
        grades_panel = self.card(body, "ПОСЛЕДНИЕ ОЦЕНКИ", ACCENT)
        # Выходные и каникулы не отображаются как дни получения оценок.
        rows = [g for g in self.db.grades(self.active_profile)
                if self.school_day_status(valid_date(g["grade_date"]) or date.min)
                == "Учебный день"]
        if not rows:
            grades_panel.add_widget(Txt(text="Оценок за учебные дни пока нет.",
                                        tint=MUTED, size=12))
        for item in rows[:40]:
            line = BoxLayout(orientation="horizontal", size_hint_y=None,
                             height=dp(43), spacing=dp(7))
            line.add_widget(Txt(text=date_ru(item["grade_date"]),
                                tint=MUTED, size=10, width=dp(82),
                                size_hint_x=None))
            line.add_widget(Txt(text=item["subject_name"], tint=WHITE, size=11))
            line.add_widget(Txt(text=grade_display(item["value"]),
                                tint=grade_color(item["value"]), size=18,
                                bold=True, align="right", width=dp(28),
                                size_hint_x=None))
            grades_panel.add_widget(line)

        calendar_panel = self.card(body, "ШКОЛЬНЫЙ КАЛЕНДАРЬ", GOLD)
        today = date.today()
        for label, start_day, end_day in [
            ("Осенние каникулы", date(today.year, 10, 24), date(today.year, 11, 8)),
            ("Зимние каникулы", date(today.year, 12, 30), date(today.year + 1, 1, 10))]:
            calendar_panel.add_widget(Txt(
                text=f"{label}: {start_day:%d.%m.%Y} — {end_day:%d.%m.%Y}",
                tint=GOLD, size=11))
        calendar_panel.add_widget(Txt(
            text="Суббота и воскресенье — выходные. Оценки за выходные и каникулы "
                 "в ленту не попадают.", tint=MUTED, size=10))
        calendar_panel.add_widget(Txt(text="БЛИЖАЙШИЕ ДНИ", tint=WHITE,
                                      size=10, bold=True))
        for offset in range(14):
            day = today + timedelta(days=offset)
            status = self.school_day_status(day)
            tint = GOLD if status == "Каникулы" else MUTED if status == "Выходной" else WHITE
            day_row = BoxLayout(size_hint_y=None, height=dp(27), spacing=dp(6))
            day_row.add_widget(Txt(text=f"{day:%d.%m} · {DAYS[day.weekday()]}",
                                   tint=WHITE, size=10))
            day_row.add_widget(Txt(text=status, tint=tint, size=10, align="right"))
            calendar_panel.add_widget(day_row)

        events_panel = self.card(body, "СОБЫТИЯ И ИЗМЕНЕНИЯ", ACCENT)
        events = list(self.db.events(self.active_profile))
        if not events:
            events_panel.add_widget(Txt(text="Пока нет событий.",
                                        tint=MUTED, size=12))
        for item in events:
            line = BoxLayout(orientation="vertical", size_hint_y=None,
                             height=dp(62), spacing=dp(3))
            line.add_widget(Txt(text=date_ru(item["event_date"]) + "  ·  " +
                                item["event_type"], tint=ACCENT, size=10))
            line.add_widget(Txt(text=item["title"], tint=WHITE, size=13, bold=True))
            if item["description"]:
                line.add_widget(Txt(text=item["description"], tint=MUTED, size=10))
            events_panel.add_widget(line)

    def page_marks(self):
        body = self.shell("marks", "Отметки",
                          "Оценки по датам и предметам")
        filters = self.card(body, "ПЕРИОД")
        qdrop = Drop(text=self.current_quarter, values=QUARTERS)
        filters.add_widget(qdrop)
        listing = self.card(body, "ОЦЕНКИ", ACCENT)
        def draw(*_):
            listing.clear_widgets()
            listing.add_widget(Txt(text="ОЦЕНКИ", tint=ACCENT, size=12, bold=True))
            rows = self.db.grades(self.active_profile, quarter=qdrop.text)
            if not rows:
                listing.add_widget(Txt(text="Оценок за этот период пока нет.",
                                       tint=MUTED, size=11))
            for item in rows:
                line = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(7))
                line.add_widget(Txt(text=date_ru(item["grade_date"]),
                                    tint=MUTED, size=10))
                line.add_widget(Txt(text=item["subject_name"],
                                    tint=WHITE, size=11))
                line.add_widget(Txt(text=grade_display(item["value"]),
                                    tint=grade_color(item["value"]),
                                    size=16, bold=True, align="right"))
                listing.add_widget(line)
        qdrop.bind(text=draw)
        draw()

    def page_finals(self):
        body = self.shell("finals", "Итоговые отметки",
                          "Итоги по предметам за каждую четверть")
        for quarter in QUARTERS:
            panel = self.card(body, quarter, ACCENT)
            rows = self.subjects()
            if not rows:
                panel.add_widget(Txt(text="Сначала добавь предметы в настройки.",
                                     tint=MUTED, size=11))
            for subject in rows:
                value = self.db.final_for(self.active_profile, subject["id"], quarter)
                line = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(8))
                line.add_widget(Txt(text=subject["name"], tint=WHITE, size=11))
                line.add_widget(Txt(text=str(value) if value else "—",
                                    tint=grade_color(value) if value else MUTED,
                                    size=14, bold=True, align="right"))
                panel.add_widget(line)

    def page_about(self):
        body = self.shell("about", "О программе", "Информация о приложении")
        panel = self.card(body, "ДНЕВНИК PRO", ACCENT)
        panel.add_widget(Txt(text="Версия 3.6", tint=WHITE, size=19, bold=True))
        panel.add_widget(Txt(
            text="Электронный дневник для учёта школьных предметов, оценок, "
                 "расписания, домашних заданий и итогов четвертей.",
            tint=MUTED, size=12))
        panel.add_widget(Txt(text="Данные хранятся локально в базе SQLite.",
                             tint=MUTED, size=11))
        panel.add_widget(Txt(text="© Дневник Pro", tint=GOLD, size=11))
        pin_row = BoxLayout(orientation="horizontal", size_hint_y=None,
                            height=dp(28), padding=[0, dp(4), 0, 0])
        pin_row.add_widget(Widget())
        pin_btn = DiaryButton(text="Служебный доступ", fill=CARD2,
                              text_color=MUTED, height=25,
                              size_hint_x=None, width=dp(132), font_size=sp(9))
        pin_btn.bind(on_release=self.open_admin_pin)
        pin_row.add_widget(pin_btn)
        body.add_widget(pin_row)

    def page_settings(self):
        if self.read_only:
            return
        body = self.shell("settings", "Настройки",
                          "Все действия по управлению дневником находятся здесь")
        profiles = self.card(body, "ПРОФИЛИ", MINT)
        profiles.padding = dp(8)
        profiles.spacing = dp(4)
        rows = self.db.profiles()
        for row in rows:
            line = BoxLayout(size_hint_y=None, height=dp(30), spacing=dp(5))
            label = row["name"] + ("  · активный" if row["id"] == self.active_profile else "")
            line.add_widget(Txt(text=label, tint=WHITE, size=12))
            if row["id"] != self.active_profile:
                switch = DiaryButton(text="Открыть", fill=ACCENT,
                                      size_hint_x=None, width=dp(70), height=27,
                                      font_size=sp(10))
                switch.bind(on_release=lambda _b, pid=row["id"]: self.switch_profile(pid))
                line.add_widget(switch)
            profiles.add_widget(line)
        if len(rows) < 2:
            name = Entry("Имя второго ученика")
            profiles.add_widget(name)
            add = DiaryButton(text="＋ Добавить ученика", fill=CARD2, height=32,
                              font_size=sp(11))
            profiles.add_widget(add)
            def add_profile(*_):
                try:
                    if not name.text.strip():
                        raise ValueError("Введи имя ученика.")
                    pid = self.db.add_profile(name.text.strip())
                    self.switch_profile(pid)
                except Exception as exc:
                    self.show_message("Профиль", str(exc))
            add.bind(on_release=add_profile)
        rename_input = Entry("Новое имя текущего профиля")
        profiles.add_widget(rename_input)
        rename = DiaryButton(text="Переименовать", fill=CARD2, height=31,
                             font_size=sp(11))
        profiles.add_widget(rename)
        def do_rename(*_):
            if rename_input.text.strip():
                self.db.rename_profile(self.active_profile, rename_input.text.strip())
                self.refresh_all()
        rename.bind(on_release=do_rename)

        quarter_panel = self.card(body, "ТЕКУЩАЯ ЧЕТВЕРТЬ", MINT)
        qdrop = Drop(text=self.current_quarter, values=QUARTERS)
        quarter_panel.add_widget(qdrop)
        set_q = DiaryButton(text="Сохранить выбранную четверть")
        quarter_panel.add_widget(set_q)
        def save_q(*_):
            self.current_quarter = qdrop.text
            self.db.set_setting("quarter", self.current_quarter)
            self.refresh_all()
        set_q.bind(on_release=save_q)

        subjects_panel = self.card(body, "ПРЕДМЕТЫ", MINT)
        subject_entry = Entry("Название предмета")
        subjects_panel.add_widget(subject_entry)
        add_subject = DiaryButton(text="Добавить предмет")
        subjects_panel.add_widget(add_subject)
        subject_list = BoxLayout(orientation="vertical", spacing=dp(4),
                                 size_hint_y=None)
        subject_list.bind(minimum_height=subject_list.setter("height"))
        subjects_panel.add_widget(subject_list)
        def redraw_subjects():
            subject_list.clear_widgets()
            ordered = self.subjects()
            for index, subject in enumerate(ordered):
                line = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
                line.add_widget(Txt(text=subject["name"], tint=WHITE, size=12))
                up = DiaryButton(text="↑", fill=CARD2,
                                 size_hint_x=None, width=dp(36), height=32)
                down = DiaryButton(text="↓", fill=CARD2,
                                   size_hint_x=None, width=dp(36), height=32)
                up.disabled = (index == 0)
                down.disabled = (index == len(ordered) - 1)
                up.bind(on_release=lambda _b, sid=subject["id"]:
                        self.db.move_subject(self.active_profile, sid, -1) or redraw_subjects())
                down.bind(on_release=lambda _b, sid=subject["id"]:
                          self.db.move_subject(self.active_profile, sid, 1) or redraw_subjects())
                line.add_widget(up)
                line.add_widget(down)
                remove = DiaryButton(
                    text="Удалить", fill="#63394B",
                    size_hint_x=None, width=dp(72), height=32,
                    font_size=sp(10))
                remove.bind(
                    on_release=lambda _b, sid=subject["id"], name=subject["name"]:
                    self.confirm(
                        "Удалить предмет?",
                        "Предмет «" + name + "» будет удалён. Вместе с ним удалятся "
                        "все его оценки, итоговые отметки и уроки в расписании. "
                        "Отменить это действие нельзя.",
                        lambda: (self.db.delete_subject(sid, self.active_profile),
                                 self.refresh_page("settings"),
                                 self.refresh_page("home"),
                                 self.refresh_page("diary"))))
                line.add_widget(remove)
                subject_list.add_widget(line)
        def create_subject(*_):
            try:
                self.db.add_subject(self.active_profile, subject_entry.text)
                subject_entry.text = ""
                redraw_subjects()
                self.refresh_page("settings")
            except Exception as exc:
                self.show_message("Предмет", str(exc))
        add_subject.bind(on_release=create_subject)
        redraw_subjects()

        grades_panel = self.card(body, "ДОБАВЛЕНИЕ ОЦЕНОК", MINT)
        grades_panel.add_widget(Txt(
            text="Можно вносить оценки за сегодня и за прошлые даты. Выбирай нужную четверть — например I или II.",
            tint=MUTED, size=11))
        quick_add = DiaryButton(text="＋ Добавить оценку", fill=ACCENT)
        grades_panel.add_widget(quick_add)
        quick_add.bind(on_release=lambda *_: self.grade_editor_popup())

        final_panel = self.card(body, "ИТОГОВЫЕ ОЦЕНКИ", GOLD)
        final_subject = Drop(text=self.subjects()[0]["name"] if self.subjects() else "Нет предметов",
                             values=[s["name"] for s in self.subjects()] or ["Нет предметов"])
        final_quarter = Drop(text=self.current_quarter, values=QUARTERS)
        final_value = Drop(text="5", values=GRADE_VALUES)
        for widget in (final_subject, final_quarter, final_value):
            final_panel.add_widget(widget)
        final_save = DiaryButton(text="Сохранить итог", fill=GOLD,
                                  text_color=BG)
        final_panel.add_widget(final_save)
        def save_final(*_):
            sid = self.subject_id_by_name(final_subject.text)
            if not sid:
                self.show_message("Итог", "Сначала добавь предмет.")
                return
            self.db.set_final(self.active_profile, sid, final_quarter.text,
                              int(final_value.text))
            self.show_message("Сохранено", "Итоговая оценка сохранена.")
            self.refresh_all()
        final_save.bind(on_release=save_final)

        schedule_panel = self.card(body, "РАСПИСАНИЕ", MINT)
        schedule_panel.add_widget(Txt(text="Добавляй уроки по дням недели. Они отобразятся на главной.",
                                      tint=MUTED, size=11))
        day = Drop(text=DAYS[0], values=DAYS[:5])
        subject_drop = Drop(text=self.subjects()[0]["name"] if self.subjects() else "Нет предметов",
                            values=[s["name"] for s in self.subjects()] or ["Нет предметов"])
        time = Entry("Время, например 08:30")
        room = Entry("Кабинет (необязательно)")
        for widget in (day, subject_drop, time, room):
            schedule_panel.add_widget(widget)
        add_lesson = DiaryButton(text="Добавить урок")
        schedule_panel.add_widget(add_lesson)
        lesson_list = BoxLayout(orientation="vertical", spacing=dp(3),
                                size_hint_y=None)
        lesson_list.bind(minimum_height=lesson_list.setter("height"))
        schedule_panel.add_widget(lesson_list)
        def redraw_lessons():
            lesson_list.clear_widgets()
            for lesson in self.db.lessons(self.active_profile):
                line = BoxLayout(size_hint_y=None, height=dp(33), spacing=dp(4))
                line.add_widget(Txt(text=f'{SHORT_DAYS[lesson["weekday"]]}  {lesson["lesson_time"]}  {lesson["subject_name"]}  {lesson["room"]}',
                                    tint=WHITE, size=10))
                delete = DiaryButton(text="×", fill="#63394B",
                                      size_hint_x=None, width=dp(36), height=30)
                delete.bind(on_release=lambda _b, lid=lesson["id"]:
                            self.confirm("Удалить урок?", "Удалить этот урок из расписания?",
                                         lambda: (self.db.delete_lesson(lid),
                                                  self.refresh_page("settings"))))
                line.add_widget(delete)
                lesson_list.add_widget(line)
        def create_lesson(*_):
            sid = self.subject_id_by_name(subject_drop.text)
            if not sid:
                self.show_message("Расписание", "Сначала добавь предмет.")
                return
            t = time.text.strip()
            if t:
                try:
                    t = datetime.strptime(t, "%H:%M").strftime("%H:%M")
                except ValueError:
                    self.show_message("Время", "Используй формат ЧЧ:ММ.")
                    return
            self.db.add_lesson(self.active_profile, DAYS.index(day.text), t, sid, room.text)
            time.text = ""; room.text = ""
            redraw_lessons()
            self.refresh_page("home")
        add_lesson.bind(on_release=create_lesson)
        redraw_lessons()

        events_panel = self.card(body, "СОБЫТИЯ И КОНТРОЛЬНЫЕ", MINT)
        event_title = Entry("Название")
        event_date = Entry("Дата ГГГГ-ММ-ДД")
        event_date.text = date.today().isoformat()
        event_desc = Entry("Описание (необязательно)")
        event_type = Drop(text="Контрольная",
                          values=["Контрольная", "Самостоятельная", "Событие", "Другое"])
        for widget in (event_title, event_date, event_type, event_desc):
            events_panel.add_widget(widget)
        save_event = DiaryButton(text="Добавить событие")
        events_panel.add_widget(save_event)
        def create_event(*_):
            try:
                self.db.add_event(self.active_profile, event_title.text,
                                  event_date.text.strip(), event_desc.text,
                                  event_type.text)
                event_title.text = ""; event_desc.text = ""
                self.show_message("Календарь", "Событие добавлено.")
                self.refresh_all()
            except Exception as exc:
                self.show_message("Событие", str(exc))
        save_event.bind(on_release=create_event)

        appearance = self.card(body, "МАСШТАБ ИНТЕРФЕЙСА")
        scale_label = Txt(text=str(round(self.scale * 100)) + "%",
                          tint=MINT, size=15, bold=True, align="center")
        appearance.add_widget(scale_label)
        slider = Slider(min=0.85, max=1.25, value=self.scale, step=0.05,
                        size_hint_y=None, height=dp(35))
        appearance.add_widget(slider)
        def scale_change(_slider, value):
            self.scale = round(value, 2)
            scale_label.text = str(round(self.scale * 100)) + "%"
            self.db.set_setting("scale", self.scale)
        slider.bind(value=scale_change)

        backup = self.card(body, "РЕЗЕРВНАЯ КОПИЯ")
        backup.add_widget(Txt(text="База данных SQLite хранится в папке данных приложения.",
                              tint=MUTED, size=11))
        backup_btn = DiaryButton(text="Создать резервную копию", fill=CARD2)
        backup.add_widget(backup_btn)
        def make_backup(*_):
            try:
                self.db.conn.commit()
                backup_conn = sqlite3.connect(BACKUP_FILE)
                try:
                    self.db.conn.backup(backup_conn)
                finally:
                    backup_conn.close()
                self.show_message("Готово", "Резервная копия создана:\n" + BACKUP_FILE)
            except Exception as exc:
                self.show_message("Ошибка копирования", str(exc))
        backup_btn.bind(on_release=make_backup)

    def switch_profile(self, profile_id):
        self.active_profile = int(profile_id)
        self.db.set_setting("active_profile", self.active_profile)
        self.refresh_all()
        self.sm.current = "home"

    def on_stop(self):
        try:
            self.db.conn.commit()
            self.db.close()
        except Exception:
            pass


if __name__ == "__main__":
    DiaryPro().run()
