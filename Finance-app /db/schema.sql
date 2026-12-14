-- Схема БД обліку фінансових показників (3НФ), багатокористувацька: дані розділені за бізнесами
CREATE TABLE users (
    id            SERIAL PRIMARY KEY,
    username      VARCHAR(50)  NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE businesses (
    id   SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL
);

-- Членство користувача в бізнесі з роллю: власник, бухгалтер, лише перегляд
CREATE TABLE memberships (
    user_id     INTEGER NOT NULL REFERENCES users (id)      ON DELETE CASCADE,
    business_id INTEGER NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
    role        VARCHAR(10) NOT NULL CHECK (role IN ('owner', 'accountant', 'viewer')),
    PRIMARY KEY (user_id, business_id)
);

CREATE TABLE categories (
    id          SERIAL PRIMARY KEY,
    business_id INTEGER NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
    name        VARCHAR(100) NOT NULL,
    kind        VARCHAR(7)   NOT NULL CHECK (kind IN ('income', 'expense')),
    cost_type   VARCHAR(8)   CHECK (cost_type IN ('fixed', 'variable')),
    -- група витрат для EBITDA: операційні, податки, амортизація, відсотки
    group_name  VARCHAR(12) NOT NULL DEFAULT 'operating'
                CHECK (group_name IN ('operating', 'tax', 'depreciation', 'interest')),
    UNIQUE (business_id, name, kind),
    CHECK (kind = 'expense' OR cost_type IS NULL),
    CHECK (kind = 'expense' OR group_name = 'operating')
);

-- Шаблони повторюваних операцій (щомісяця в обраний день)
CREATE TABLE recurring (
    id             SERIAL PRIMARY KEY,
    business_id    INTEGER NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
    category_id    INTEGER NOT NULL REFERENCES categories (id) ON DELETE RESTRICT,
    amount         NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    description    VARCHAR(255)  NOT NULL DEFAULT '',
    day_of_month   INTEGER NOT NULL CHECK (day_of_month BETWEEN 1 AND 31),
    start_date     DATE NOT NULL,
    end_date       DATE,
    last_generated DATE,
    active         BOOLEAN NOT NULL DEFAULT TRUE,
    CHECK (end_date IS NULL OR end_date >= start_date)
);

CREATE TABLE transactions (
    id           BIGSERIAL PRIMARY KEY,
    business_id  INTEGER       NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
    category_id  INTEGER       NOT NULL REFERENCES categories (id) ON DELETE RESTRICT,
    op_date      DATE          NOT NULL,
    amount       NUMERIC(14,2) NOT NULL CHECK (amount > 0),   -- завжди в гривнях
    description  VARCHAR(255)  NOT NULL DEFAULT '',
    recurring_id INTEGER REFERENCES recurring (id) ON DELETE SET NULL
);
CREATE INDEX idx_transactions_biz_date ON transactions (business_id, op_date);
CREATE INDEX idx_transactions_category ON transactions (category_id);
-- одна автоматична операція на шаблон і дату (захист від дублювання)
CREATE UNIQUE INDEX uq_transactions_recurring ON transactions (recurring_id, op_date)
    WHERE recurring_id IS NOT NULL;

-- Квартальний план (доходи та прибуток)
CREATE TABLE plans (
    business_id   INTEGER NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
    year          INTEGER NOT NULL CHECK (year BETWEEN 2000 AND 2100),
    quarter       INTEGER NOT NULL CHECK (quarter BETWEEN 1 AND 4),
    income_target NUMERIC(14,2) CHECK (income_target >= 0),
    profit_target NUMERIC(14,2),
    PRIMARY KEY (business_id, year, quarter)
);

-- Місячний бюджет за статтями витрат (month — перше число місяця)
CREATE TABLE budgets (
    business_id INTEGER NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
    category_id INTEGER NOT NULL REFERENCES categories (id) ON DELETE CASCADE,
    month       DATE NOT NULL CHECK (EXTRACT(DAY FROM month) = 1),
    amount      NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    PRIMARY KEY (category_id, month)
);

-- Налаштування бізнесу (початковий залишок коштів: opening_cash)
CREATE TABLE settings (
    business_id INTEGER NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
    key         VARCHAR(30) NOT NULL,
    value       NUMERIC(14,2) NOT NULL,
    PRIMARY KEY (business_id, key)
);

-- Кеш офіційного курсу НБУ по днях (гривень за одиницю валюти)
CREATE TABLE fx_rates (
    code      CHAR(3) NOT NULL,
    rate_date DATE    NOT NULL,
    rate      NUMERIC(14,6) NOT NULL CHECK (rate > 0),
    PRIMARY KEY (code, rate_date)
);

-- Автоматична розсилка PDF-звіту за розкладом (weekday: 0 = понеділок)
CREATE TABLE report_schedules (
    id          SERIAL PRIMARY KEY,
    business_id INTEGER NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
    email       VARCHAR(254) NOT NULL,
    recipient   VARCHAR(101) NOT NULL,
    weekday     INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    hour        INTEGER NOT NULL CHECK (hour BETWEEN 0 AND 23),
    currency    CHAR(3) NOT NULL DEFAULT 'UAH',
    period_days INTEGER NOT NULL DEFAULT 30 CHECK (period_days BETWEEN 0 AND 3660),  -- 0 = весь час
    last_sent   DATE,
    last_status VARCHAR(200)
);
