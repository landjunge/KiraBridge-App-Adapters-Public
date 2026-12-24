import sys
import threading

import pytest

from kirabridge_app_adapters import HostError, NotDispatched
from kirabridge_app_adapters.transport import Worker

# Echoes each line with its process id; "die" and "hang" simulate a failing helper.
HELPER = """
import json, os, sys, time
for line in sys.stdin:
    request = json.loads(line)
    with open(sys.argv[1], 'a') as log:
        log.write(request + chr(10))
    if request == 'die':
        os._exit(1)
    if request == 'hang':
        time.sleep(30)
    print(os.getpid(), request, flush=True)
"""


@pytest.fixture
def helper(tmp_path):
    log = tmp_path / "seen"
    worker = Worker([sys.executable, "-c", HELPER, str(log)])
    yield worker, log
    worker.close()


def test_one_process_serves_many_requests(helper):
    worker, _ = helper
    pids = {worker.request("a", 10).split()[0] for _ in range(5)}
    assert len(pids) == 1


@pytest.mark.parametrize(("request_", "code"), [("die", "worker_exited"), ("hang", "timeout")])
def test_failure_after_sending_is_reported_and_never_resent(helper, request_, code):
    worker, log = helper
    first = worker.request("a", 10).split()[0]
    with pytest.raises(HostError) as error:
        worker.request(request_, 1)
    assert error.value.code == code
    assert worker.request("b", 10).split()[0] != first
    assert log.read_text().split() == ["a", request_, "b"]


def test_concurrent_requests_get_their_own_answers(helper):
    worker, _ = helper
    answers = {}
    threads = [threading.Thread(target=lambda n=n: answers.update({n: worker.request(n, 20)}))
               for n in "abcdefgh"]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert all(answers[n].split()[1] == n for n in "abcdefgh")


def test_missing_helper_means_nothing_was_sent():
    with pytest.raises(NotDispatched):
        Worker(["/no/such/helper"]).request("a", 1)
