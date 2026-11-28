import argparse

from app import initialize_database


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create or refresh the local NutriBot SQLite database.")
    parser.add_argument("--reset", action="store_true", help="Replace reference rows and clear tracker history; keep no custom rows.")
    args = parser.parse_args()
    initialize_database(force=args.reset)
    print("NutriBot database is ready.")

