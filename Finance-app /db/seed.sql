-- Демонстраційні дані: бізнес без власника (його отримає перший зареєстрований користувач)
INSERT INTO businesses (id, name) VALUES (1, 'Демо-бізнес');
SELECT setval(pg_get_serial_sequence('businesses', 'id'), 1);

INSERT INTO categories (business_id, name, kind, cost_type, group_name) VALUES
    (1, 'Продаж товарів', 'income', NULL, 'operating'),
    (1, 'Послуги', 'income', NULL, 'operating'),
    (1, 'Оренда', 'expense', 'fixed', 'operating'),
    (1, 'Зарплата', 'expense', 'fixed', 'operating'),
    (1, 'Закупівля товарів', 'expense', 'variable', 'operating'),
    (1, 'Маркетинг', 'expense', 'variable', 'operating'),
    (1, 'Податки', 'expense', 'variable', 'tax'),
    (1, 'Амортизація', 'expense', 'fixed', 'depreciation');

INSERT INTO transactions (business_id, category_id, op_date, amount, description)
SELECT c.business_id, c.id,
       (date_trunc('month', current_date) - make_interval(months => n))::date + 4,
       CASE c.name
            WHEN 'Продаж товарів'    THEN 90000 + (n * 7919) % 18000
            WHEN 'Послуги'           THEN 30000 + (n * 3571) % 9000
            WHEN 'Оренда'            THEN 15000
            WHEN 'Зарплата'         THEN 48000
            WHEN 'Закупівля товарів' THEN 38000 + (n * 5113) % 12000
            WHEN 'Маркетинг'         THEN 6000 + (n * 1297) % 4000
            WHEN 'Податки'           THEN 7000 + (n * 811) % 2500
            WHEN 'Амортизація'       THEN 4000
       END,
       'Демонстраційний запис'
FROM categories c CROSS JOIN generate_series(0, 11) AS n
WHERE c.business_id = 1;

INSERT INTO plans (business_id, year, quarter, income_target, profit_target)
VALUES (1, EXTRACT(YEAR FROM current_date)::int, EXTRACT(QUARTER FROM current_date)::int, 400000, 120000);
INSERT INTO settings (business_id, key, value) VALUES (1, 'opening_cash', 250000);

-- місячний бюджет на поточний місяць і шаблони повторюваних витрат
INSERT INTO budgets (business_id, category_id, month, amount)
SELECT 1, id, date_trunc('month', current_date)::date,
       CASE name WHEN 'Оренда' THEN 15000 WHEN 'Зарплата' THEN 48000
                 WHEN 'Закупівля товарів' THEN 40000 WHEN 'Маркетинг' THEN 8000 END
FROM categories WHERE business_id = 1 AND name IN ('Оренда','Зарплата','Закупівля товарів','Маркетинг');
INSERT INTO recurring (business_id, category_id, amount, description, day_of_month, start_date, last_generated)
SELECT 1, id, 15000, 'Оренда офісу', 5, date_trunc('month', current_date)::date, current_date
FROM categories WHERE business_id = 1 AND name = 'Оренда';
