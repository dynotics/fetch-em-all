# fetch-em-all
Fetch 'Em All: a Pokédex & team builder by Ryan Gao, Hevin Amin and Dylan Chin

## Setup
1. Install MySQL and start it (on a Mac: `brew install mysql`, then `brew services start mysql`)
2. Load the database (press Enter at the password prompt if root has no password):
   ```
   mysql -u root -p < sql/create_tables.sql
   mysql -u root -p < sql/insert_data.sql
   ```
3. Make a virtual environment and install the packages:
   ```
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env` and fill in your MySQL password and a `SECRET_KEY`
5. Run it with `flask --app app run --debug --port 5001` and open http://127.0.0.1:5001 (on Macs, for me AirPlay already uses port 5000)

