-- Схема БД після міграцій 0001 + 0002 (SQLite)
PRAGMA foreign_keys = ON;

CREATE TABLE groups (
    id INTEGER NOT NULL,
    name VARCHAR(50) NOT NULL,
    CONSTRAINT pk_groups PRIMARY KEY (id),
    CONSTRAINT uq_groups_name UNIQUE (name)
);

CREATE TABLE students (
    id INTEGER NOT NULL,
    first_name VARCHAR(100) NOT NULL,
    last_name VARCHAR(100) NOT NULL,
    average_grade FLOAT NOT NULL,
    group_id INTEGER NOT NULL,
    CONSTRAINT ck_students_grade_range
        CHECK (average_grade >= 0 AND average_grade <= 100),
    CONSTRAINT fk_students_group_id_groups
        FOREIGN KEY (group_id) REFERENCES groups (id) ON DELETE CASCADE,
    CONSTRAINT pk_students PRIMARY KEY (id)
);

-- міграція 0002 (add student email)
ALTER TABLE students ADD COLUMN email VARCHAR(255);
CREATE UNIQUE INDEX ix_students_email ON students (email);
