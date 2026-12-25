"""Run under Jython 2.7 with an installed Autopsy's jars by test_jython.py.

Loads the real plugin the way Autopsy does and exercises process control. It
does not open a case and does not run an ingest.
"""
import os
import sys
import tempfile
import time

plugin, python = sys.argv[1:3]
sys.path.append(plugin)
import CorroboraArtifactAnalyzer as module  # noqa: E402

reload(module)
from java.io import File  # noqa: E402
from java.io import IOException  # noqa: E402
from java.lang import ProcessBuilder  # noqa: E402
from org.sleuthkit.autopsy.casemodule import Case  # noqa: E402
from org.sleuthkit.autopsy.casemodule.services import FileManager  # noqa: E402
from org.sleuthkit.autopsy.ingest import DataSourceIngestModule  # noqa: E402
from org.sleuthkit.autopsy.ingest import DataSourceIngestModuleProgress  # noqa: E402
from org.sleuthkit.autopsy.ingest import IngestJobContext  # noqa: E402
from org.sleuthkit.autopsy.ingest import IngestModuleFactory  # noqa: E402
from org.sleuthkit.datamodel import AbstractFile  # noqa: E402
from org.sleuthkit.datamodel import Blackboard  # noqa: E402
from org.sleuthkit.datamodel import BlackboardArtifact  # noqa: E402

factory = module.CorroboraArtifactAnalyzerFactory()
assert isinstance(factory, IngestModuleFactory)
assert factory.getModuleDisplayName() == "Corrobora Artifact Analyzer"
assert factory.getModuleVersionNumber() == "0.3.0"
assert factory.isDataSourceIngestModuleFactory() and not factory.isFileIngestModuleFactory()
instance = factory.createDataSourceIngestModule(None)
assert isinstance(instance, DataSourceIngestModule)

used = {
    Case: ["getCurrentCaseThrows", "getSleuthkitCase", "getServices", "getTempDirectory"],
    FileManager: ["findFiles"],
    IngestJobContext: ["dataSourceIngestIsCancelled", "getJobId"],
    DataSourceIngestModuleProgress: ["switchToDeterminate", "switchToIndeterminate", "progress"],
    AbstractFile: ["isFile", "getName", "getId", "getSize", "getUniquePath", "getSha256Hash",
                   "isMetaFlagSet", "newDataArtifact", "getArtifacts"],
    Blackboard: ["getOrAddArtifactType", "getOrAddAttributeType", "getAttributeType",
                 "postArtifacts"],
    BlackboardArtifact: ["getAttribute"],
}
for java_class, names in used.items():
    available = set([method.getName() for method in java_class.getMethods()])
    missing = [name for name in names if name not in available]
    assert not missing, "%s lacks %s" % (java_class, missing)


class Context(object):
    def __init__(self, cancel_after):
        self.moment = time.time() + cancel_after

    def dataSourceIngestIsCancelled(self):
        return time.time() > self.moment


def stop(code, context, timeout, limit):
    """Run a process in a working folder, then clean up as the plugin does."""
    base = tempfile.mkdtemp()
    work = tempfile.mkdtemp(prefix=module.bridge.WORK_PREFIX, dir=base)
    output = File(work, module.bridge.RESULT_NAME)
    builder = ProcessBuilder([python, "-u", "-c", code])
    builder.redirectOutput(output)
    terminator = module.EngineTerminator(context, timeout, [output], limit)
    started = time.time()
    try:
        module.run_process(builder, terminator)
    except IOException as error:
        # ExecUtil could not stop it, which it can do only inside a full
        # Autopsy. The plugin's own fallback must still have stopped it.
        assert "InaccessibleObjectException" in str(error.getCause()), error
        print("fallback-used")
    finally:
        module.bridge.clean_work_dir(base, work)
        os.rmdir(base)
    assert time.time() - started < 15
    return terminator.reason


sleep = "import time; time.sleep(60)"
flood = "import time\nwhile True: print('x' * 10000); time.sleep(0.01)"
assert stop(sleep, Context(2), 60, 1000) == "cancelled"
assert stop(sleep, Context(60), 2, 1000) == "engine_timeout"
assert stop(flood, Context(60), 60, 50000) == "engine_output_too_large"
assert stop("pass", Context(60), 60, 1000) is None


class FakeCase(object):
    """Stands in for an open case with three files. Nothing is written to a case."""

    def __init__(self, folder):
        self.folder = folder

    def getCurrentCaseThrows(self):
        return self

    getSleuthkitCase = getBlackboard = getServices = getFileManager = getCurrentCaseThrows

    def getTempDirectory(self):
        return self.folder

    getCaseDirectory = getTempDirectory

    def findFiles(self, _source, pattern):
        return [FakeFile(), FakeFile(), FakeFile()] if pattern == "$MFT" else []


class FakeFile(object):
    def isFile(self):
        return True

    def getName(self):
        return "$MFT"

    def getId(self):
        return 1


class FakeProgress(object):
    def switchToIndeterminate(self):
        pass

    def switchToDeterminate(self, _units):
        pass

    def progress(self, *_arguments):
        pass


class Run(module.CorroboraDataSourceModule):
    """The real module, with only the work on one file and the inbox replaced."""

    def __init__(self, cancel_at):
        module.CorroboraDataSourceModule.__init__(self)
        self.context = Context(60)
        self.settings = {"max_files_per_data_source": 10}
        self.cancel_at = cancel_at
        self.calls = 0
        self.messages = []

    def _process_file(self, item, base, counts):
        self.calls += 1
        if self.calls == self.cancel_at:
            raise module.Cancelled()
        counts["new records"] += 1

    def _message(self, kind, subject, details):
        self.messages.append((str(kind), subject, details))


class CancelledAfterFailure(Run):
    """The only file fails, and the run is cancelled before the failure is in the case."""

    _process_file = module.CorroboraDataSourceModule._process_file.im_func

    def __init__(self):
        Run.__init__(self, 0)
        self.settings = {"max_files_per_data_source": 1}

    def _run_engine(self, item, parser, work, state):
        self.context = Context(-1)
        raise module.bridge.BridgeError("engine_timeout", "Invented failure.")


class Failing(Run):
    """The only file fails at the given step. Its failure is kept here, not in a case."""

    _process_file = module.CorroboraDataSourceModule._process_file.im_func

    def __init__(self, error, recordable=True):
        Run.__init__(self, 0)
        self.settings = {"max_files_per_data_source": 1}
        self.error = error
        self.recordable = recordable
        self.recorded = []

    def _run_engine(self, item, parser, work, state):
        raise self.error

    def _import(self, item, results, counts):
        if not self.recordable:
            raise IOException("Invented failure.")
        self.recorded += [dict(attributes) for _, attributes in results]


class UnreachableFolder(object):
    """Java reports 0 for every size on a drive that cannot be reached."""

    def getTotalSpace(self):
        return 0

    getUsableSpace = getTotalSpace


def recorded_code(error, free_space_limit):
    """What is recorded for an error, if less free space than the limit counts as full."""
    real, module.FULL_DRIVE_BYTES = module.FULL_DRIVE_BYTES, free_space_limit
    try:
        run = Failing(error)
        run.process(None, FakeProgress())
        return run.recorded[0]["CORROBORA_ISSUE_CODE"]
    finally:
        module.FULL_DRIVE_BYTES = real


folder = tempfile.mkdtemp()
real_case, module.Case = module.Case, FakeCase(folder)
try:
    for cancel_at, kind, subject, text in (
            (3, "WARNING", "Cancelled: results are incomplete", "after 2 of 3 files"),
            (0, "INFO", "Finished", "Files examined: 3. Records added: 3.")):
        run = Run(cancel_at)
        assert str(run.process(None, FakeProgress())) == "OK"
        assert len(run.messages) == 1, run.messages
        assert run.messages[0][:2] == (kind, subject), run.messages
        assert text in run.messages[0][2], run.messages
    run = CancelledAfterFailure()
    assert str(run.process(None, FakeProgress())) == "OK"
    assert [message[1] for message in run.messages] == ["Cancelled: results are incomplete"]
    assert "Files not processed: 1." in run.messages[0][2], run.messages

    cut_off = module.bridge.BridgeError("result_invalid", "Invented.")
    timeout = module.bridge.BridgeError("engine_timeout", "Invented.")
    always, never = 1 << 62, 0
    assert recorded_code(IOException("Invented."), always) == "not_enough_space"
    assert recorded_code(cut_off, always) == "not_enough_space"
    assert recorded_code(timeout, always) == "engine_timeout"
    assert recorded_code(IOException("Invented."), never) == "module_error"
    assert recorded_code(cut_off, never) == "result_invalid"

    for limit, full in ((never, False), (always, True)):
        real, module.FULL_DRIVE_BYTES = module.FULL_DRIVE_BYTES, limit
        run = Failing(cut_off, recordable=False)
        run.process(None, FakeProgress())
        module.FULL_DRIVE_BYTES = real
        assert "Failures that could not be added to the case: 1." in run.messages[0][2]
        assert ("The drive with the case is full." in run.messages[0][2]) == full

    # A file stands where the working folder should be, so it cannot be made.
    blocked = os.path.join(folder, "blocked")
    open(blocked, "w").close()
    module.Case = FakeCase(blocked)
    run = Failing(None)
    run.process(None, FakeProgress())
    assert run.recorded[0]["CORROBORA_ISSUE_CODE"] == "module_error"
    assert run.messages[0][1] == "Finished with problems", run.messages
    assert recorded_code(None, always) == "not_enough_space"
    os.remove(blocked)
    assert not module.is_full(UnreachableFolder())
finally:
    module.Case = real_case
    os.rmdir(os.path.join(folder, "CorroboraArtifactAnalyzer"))
    os.rmdir(folder)
print("autopsy-check-ok")
