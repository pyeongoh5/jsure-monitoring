import os
import psycopg2


class PostgreSQLConnection:
    def __init__(self):
        self.conn = None

    def connect(self):
        print('connect:', os.getenv("DATABASE_URL"))
        self.conn = psycopg2.connect(os.getenv("DATABASE_URL"))
        return self.conn

    def get_cursor(self):
        return self.conn.cursor()