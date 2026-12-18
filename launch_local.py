"""Windows entry point. Bind successfully before opening the browser."""
import webbrowser
from waitress import create_server
from run import create_app

if __name__ == "__main__":
    server = create_server(create_app(demo=True), host="127.0.0.1", port=5000)
    print("BloodBridge is ready at http://127.0.0.1:5000. Keep this window open.")
    webbrowser.open("http://127.0.0.1:5000/")
    server.run()
