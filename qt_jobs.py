"""Short asynchronous desktop commands with deadlines and cancellation."""

import json

from PyQt6 import QtCore as C


class Jobs(C.QObject):
    def __init__(self, parent):
        super().__init__(parent)
        self.pending = set()

    def run(self, args, done, data=None, timeout=6000):
        child = C.QProcess(self)
        self.pending.add(child)
        env = C.QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C.UTF-8")
        child.setProcessEnvironment(env)
        child.setStandardErrorFile(C.QProcess.nullDevice())
        timer = C.QTimer(child, singleShot=True, interval=timeout)
        timer.timeout.connect(child.kill)

        def finish(ok):
            if child not in self.pending:
                return
            self.pending.remove(child)
            timer.stop()
            reply = (
                bytes(child.readAllStandardOutput()).decode(errors="replace").strip()
            )
            child.deleteLater()
            done(reply if ok else None)

        child.finished.connect(
            lambda code, status: finish(
                code == 0 and status == C.QProcess.ExitStatus.NormalExit
            )
        )
        child.errorOccurred.connect(
            lambda reason: (
                finish(False)
                if reason == C.QProcess.ProcessError.FailedToStart
                else None
            )
        )
        child.start(args[0], args[1:])
        if data is not None:
            child.write(json.dumps(data).encode())
        child.closeWriteChannel()
        timer.start()

    def stop(self):
        while self.pending:
            child = self.pending.pop()
            child.kill()
            child.waitForFinished(200)
            child.deleteLater()
