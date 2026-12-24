from wreq.blocking import Client


def main():
    with Client() as client:
        with client.post(
            "https://httpbin.io/anything",
            form=[("key", "value")],
        ) as resp:
            print(resp.text())


if __name__ == "__main__":
    main()
