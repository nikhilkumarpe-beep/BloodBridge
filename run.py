from bloodbridge import app, init_db


def main():
    with app.app_context():
        init_db()
    app.run(host='127.0.0.1', port=5000)


if __name__ == '__main__':
    main()
