import sys


def result(text: str = "") -> None:
    print(text)


def progress(text: str) -> None:
    if sys.stderr.isatty():
        sys.stderr.write(f"\r\033[K  {text}")
        sys.stderr.flush()


def error(text: str) -> None:
    print("error: " + " ".join(line.strip() for line in text.splitlines() if line.strip()), file=sys.stderr)


def ask(question: str) -> str:
    try:
        return input(question).strip()
    except EOFError:
        return ""
