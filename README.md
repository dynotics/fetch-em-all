# Fetch 'Em All — Pokédex Web Database Application

Python / Flask, HTML / CSS, MySQL.

## Setup

```bash
pip install flask pymysql
mysql -u root -p < schema.sql      # creates database fetch_em_all
mysql -u root -p < seed.sql        # sample data
export DB_USER=root DB_PASSWORD=yourpassword   # optional: DB_HOST, DB_PORT, DB_NAME, SECRET_KEY
python app.py                      # http://127.0.0.1:5000
```

Requires MySQL 8+ (or MariaDB 10.5+) because the evolution chain uses a recursive CTE.

Demo accounts: `ash / pikachu123`, `misty / starmie123`, `brock / onix1234`.
