import sys


def result(text=""):
    print(text)


def progress(text):
    if sys.stderr.isatty():
        sys.stderr.write(f"\r\033[K  {text}")
        sys.stderr.flush()


def error(text):
    print("error: " + " ".join(line.strip() for line in text.splitlines() if line.strip()), file=sys.stderr)
