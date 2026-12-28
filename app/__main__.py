from . import create_app


def main():
    app = create_app()
    if len(app.config["ZHIFAN_TOKEN"]) < 24:
        raise SystemExit("Set ZHIFAN_TOKEN for Java and the algorithm worker")
    app.run(host="127.0.0.1", port=18082)


if __name__ == "__main__":
    main()
