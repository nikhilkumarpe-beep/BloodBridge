"""Start the standalone inventory demo on the local machine."""

from inventory_demo import create_demo

app = create_demo()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
