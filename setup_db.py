import pymysql
import os

from dotenv import load_dotenv

def create_database():
    load_dotenv()
    try:
        # Connect to MySQL server (no database selected)
        connection = pymysql.connect(
            host=os.getenv('DB_SETUP_HOST', 'localhost'),
            user=os.environ['DB_SETUP_USER'],
            password=os.environ['DB_SETUP_PASSWORD'],
            charset='utf8mb4',
            cursorclass=pymysql.cursors.DictCursor
        )

        try:
            with connection.cursor() as cursor:
                # Create database if it doesn't exist
                cursor.execute("CREATE DATABASE IF NOT EXISTS blood_donation_system")
                print("Database 'blood_donation_system' created or already exists.")
        finally:
            connection.close()
            
    except Exception as e:
        raise SystemExit(f"Error creating database: {e}") from e

if __name__ == "__main__":
    create_database()
