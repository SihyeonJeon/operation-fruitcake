"""What an automation runs when it wakes the Sprite."""
from .records import Records, stamp
from .wake import Waker


def main():
    waker = Waker(Records())
    for line in waker.run_due():
        print(stamp(), line)
    problem = waker.sync()
    if problem:
        print(stamp(), "schedule not updated:", problem)


if __name__ == "__main__":
    main()
