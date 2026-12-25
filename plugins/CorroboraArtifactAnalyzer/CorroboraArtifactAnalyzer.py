# -*- coding: utf-8 -*-
"""Corrobora Artifact Analyzer: Autopsy data source ingest module (Jython 2.7).

Pre-Alpha. Version 0.3.0 compares the created times in the NTFS $MFT, and still
reads the synthetic demonstration files.

This file is the integration layer: it exports files through Autopsy, runs the
packaged engine and posts results to the Blackboard. All parsing happens in the
engine; checks that need no Autopsy API are in corrobora_bridge.py.
"""

import os

import jarray
from java.io import File
from java.io import FileOutputStream
from java.io import IOException
from java.lang import Long
from java.lang import ProcessBuilder
from java.lang import System
from java.lang import Throwable
from java.nio.file import Files
from java.nio.file.attribute import FileAttribute
from java.security import MessageDigest
from java.util import ArrayList
from java.util import UUID
from java.util.concurrent import TimeUnit
from java.util.logging import Level

from org.sleuthkit.autopsy.casemodule import Case
from org.sleuthkit.autopsy.coreutils import ExecUtil
from org.sleuthkit.autopsy.coreutils import Logger
from org.sleuthkit.autopsy.coreutils import PlatformUtil
from org.sleuthkit.autopsy.ingest import DataSourceIngestModule
from org.sleuthkit.autopsy.ingest import IngestMessage
from org.sleuthkit.autopsy.ingest import IngestModule
from org.sleuthkit.autopsy.ingest import IngestModuleFactoryAdapter
from org.sleuthkit.autopsy.ingest import IngestServices
from org.sleuthkit.autopsy.ingest.IngestModule import IngestModuleException
from org.sleuthkit.datamodel import BlackboardArtifact
from org.sleuthkit.datamodel import BlackboardAttribute
from org.sleuthkit.datamodel import ReadContentInputStream
from org.sleuthkit.datamodel import TskData

import corrobora_bridge as bridge

MODULE_NAME = "Corrobora Artifact Analyzer"
PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
BUFFER_SIZE = 1024 * 1024
# A step that fails with less free space than this is reported as a full drive.
FULL_DRIVE_BYTES = 1024 * 1024


def is_full(folder):
    """Whether the folder's drive is full. Java reports 0 for a drive it cannot reach."""
    return folder.getTotalSpace() > 0 and folder.getUsableSpace() < FULL_DRIVE_BYTES


class Cancelled(Exception):
    """The examiner cancelled the module or the ingest job."""


class EngineTerminator(ExecUtil.ProcessTerminator):
    """Stops the engine on cancellation, timeout or runaway output."""

    def __init__(self, context, timeout_seconds, outputs, max_output_bytes):
        self.context = context
        self.deadline = System.nanoTime() + timeout_seconds * 1000000000
        self.outputs = outputs
        self.max_output_bytes = max_output_bytes
        self.reason = None

    def shouldTerminateProcess(self):
        if self.context.dataSourceIngestIsCancelled():
            self.reason = "cancelled"
        elif System.nanoTime() - self.deadline > 0:
            self.reason = "engine_timeout"
        elif max([output.length() for output in self.outputs]) > self.max_output_bytes:
            self.reason = "engine_output_too_large"
        return self.reason is not None


def run_process(builder, terminator):
    """Run a process under Autopsy's supervision and never leave it running.

    ExecUtil raises an exception if it cannot stop the process. The process
    would then go on, holding the exported evidence open.
    """
    process = builder.start()
    try:
        return ExecUtil.waitForTermination(
            "corrobora-engine", process, 1, TimeUnit.SECONDS, terminator)
    finally:
        if process.isAlive():
            process.destroyForcibly()
            process.waitFor(10, TimeUnit.SECONDS)


class CorroboraArtifactAnalyzerFactory(IngestModuleFactoryAdapter):

    def getModuleDisplayName(self):
        return MODULE_NAME

    def getModuleDescription(self):
        return ("Pre-Alpha, not for casework. Lists files whose created time differs between "
                "$STANDARD_INFORMATION and $FILE_NAME in the NTFS $MFT, with provenance. Also "
                "reads SYNTHETIC demonstration files (*" + bridge.FILE_SUFFIX + ").")

    def getModuleVersionNumber(self):
        return bridge.PLUGIN_VERSION

    def isDataSourceIngestModuleFactory(self):
        return True

    def createDataSourceIngestModule(self, ingestOptions):
        return CorroboraDataSourceModule()


class CorroboraDataSourceModule(DataSourceIngestModule):

    def __init__(self):
        self.logger = Logger.getLogger(MODULE_NAME)
        self.context = None

    def startUp(self, context):
        self.context = context
        try:
            self.settings = bridge.load_settings(PLUGIN_DIR)
            self.schema = bridge.load_result_schema(PLUGIN_DIR)
            platform = bridge.platform_name(
                PlatformUtil.isWindowsOS(), PlatformUtil.isLinuxOS(), System.getProperty("os.arch"))
            self.engine = bridge.locate_engine(PLUGIN_DIR, platform)
        except bridge.BridgeError as error:
            raise IngestModuleException(MODULE_NAME + ": " + error.message)

    def process(self, dataSource, progressBar):
        progressBar.switchToIndeterminate()
        case = Case.getCurrentCaseThrows()
        self.case_folder = File(case.getCaseDirectory())
        self.blackboard = case.getSleuthkitCase().getBlackboard()
        self.types = {}

        manager = case.getServices().getFileManager()
        files = [item for pattern in bridge.FILE_SEARCHES
                 for item in manager.findFiles(dataSource, pattern)
                 if item.isFile() and bridge.parser_for(item.getName())]
        skipped = max(0, len(files) - self.settings["max_files_per_data_source"])
        files = files[:len(files) - skipped]

        base = File(case.getTempDirectory(), "CorroboraArtifactAnalyzer")

        counts = {"new records": 0, "old records": 0, "new issues": 0, "old issues": 0,
                  "failed": 0, "not recorded": 0}
        progressBar.switchToDeterminate(max(1, len(files)))
        examined = 0
        try:
            for item in files:
                self._check_cancelled()
                progressBar.progress("File %d of %d" % (examined + 1, len(files)), examined)
                self._process_file(item, base, counts)
                examined += 1
        except Cancelled:
            # Results already posted remain in the case, so say that they are incomplete.
            self._summarize(len(files), examined, skipped, counts, True)
            return IngestModule.ProcessResult.OK
        progressBar.progress(max(1, len(files)))

        self._summarize(len(files), examined, skipped, counts, False)
        if counts["failed"] or skipped:
            return IngestModule.ProcessResult.ERROR
        return IngestModule.ProcessResult.OK

    def _check_cancelled(self):
        if self.context.dataSourceIngestIsCancelled():
            raise Cancelled()

    # One file ---------------------------------------------------------------

    def _process_file(self, item, base, counts):
        """Process one file. A failure is recorded and the next file still runs."""
        state = {"sha256": None}
        parser = bridge.parser_for(item.getName())
        try:
            work = None
            try:
                Files.createDirectories(base.toPath())
                work = Files.createTempDirectory(
                    base.toPath(), bridge.WORK_PREFIX, jarray.array([], FileAttribute)).toFile()
                document = self._run_engine(item, parser, work, state)
            except Cancelled:
                raise
            except (Exception, Throwable) as error:
                # Checked before the clean-up, which makes room again. A full drive can also cut
                # off the engine's result, which then is not valid.
                known = isinstance(error, bridge.BridgeError) and error.code != "result_invalid"
                if known or not is_full(base.getParentFile()):
                    raise
                raise bridge.BridgeError(
                    "not_enough_space",
                    "The drive with Autopsy's temporary folder was full when processing failed.")
            finally:
                if work is not None:
                    self._clean(base, work)
            results = list(bridge.result_items(document, self._allocation(item)))
            self._import(item, results, counts)
            return
        except Cancelled:
            raise
        except bridge.BridgeError as error:
            code, message = error.code, error.message
        except (Exception, Throwable) as error:
            # Exception text can quote evidence, so only its type is recorded.
            code, message = "module_error", "Unexpected error: " + type(error).__name__

        counts["failed"] += 1
        self.logger.log(Level.SEVERE, "Object %d not processed: %s" % (item.getId(), code))
        try:
            failure = bridge.issue_attributes(
                parser, code, message, "error", state["sha256"])
            self._import(item, [(bridge.ISSUE_TYPE, failure)], counts)
        except Cancelled:
            raise
        except (Exception, Throwable) as error:
            counts["not recorded"] += 1
            self.logger.log(
                Level.SEVERE, "Object %d: the failure could not be added to the case: %s"
                % (item.getId(), type(error).__name__))

    def _run_engine(self, item, parser, work, state):
        evidence = File(work, bridge.EVIDENCE_NAME)
        request = File(work, bridge.REQUEST_NAME)
        result = File(work, bridge.RESULT_NAME)
        log = File(work, bridge.LOG_NAME)

        self._export(item, evidence, state)
        source = {
            "autopsy_content_id": item.getId(),
            "original_name": item.getName(),
            "original_path": item.getUniquePath(),
            "expected_sha256": state["sha256"],
        }
        request_id = UUID.randomUUID().toString()
        bridge.write_request(
            request.getPath(), request_id, source, evidence.getAbsolutePath(), self.settings,
            parser)

        # An argument list, so no shell ever interprets anything.
        command = ArrayList()
        for argument in (self.engine, "analyze", "--request", request.getAbsolutePath()):
            command.add(argument)
        builder = ProcessBuilder(command)
        builder.directory(File(self.engine).getParentFile())
        builder.redirectOutput(result)
        builder.redirectError(log)
        terminator = EngineTerminator(self.context, self.settings["engine_timeout_seconds"],
                                      [result, log], self.settings["max_result_bytes"])
        try:
            exit_code = run_process(builder, terminator)
        except IOException:
            if terminator.reason is None:
                raise
            exit_code = -1

        if terminator.reason == "cancelled":
            raise Cancelled()
        if terminator.reason is not None:
            raise bridge.BridgeError(terminator.reason, "The engine was stopped: "
                                     + terminator.reason.replace("_", " ") + ".")
        return bridge.read_result(
            result.getPath(), exit_code, self.schema, request_id, source, self.settings, parser)

    def _export(self, item, target, state):
        """Copy the content read-only and store the SHA-256 of the bytes read."""
        size = item.getSize()
        if size > self.settings["max_input_bytes"]:
            raise bridge.BridgeError(
                "input_too_large", "The file is larger than the configured limit.")
        if not bridge.has_room(size, target.getParentFile().getUsableSpace(), self.settings):
            raise bridge.BridgeError(
                "not_enough_space",
                "Autopsy's temporary folder has no room for a copy of the file and its result.")
        digest = MessageDigest.getInstance("SHA-256")
        buffer = jarray.zeros(BUFFER_SIZE, "b")
        total = 0
        stream = ReadContentInputStream(item)
        try:
            output = FileOutputStream(target)
            try:
                while True:
                    self._check_cancelled()
                    count = stream.read(buffer)
                    if count <= 0:
                        break
                    digest.update(buffer, 0, count)
                    output.write(buffer, 0, count)
                    total += count
            finally:
                output.close()
        finally:
            stream.close()
        if total != size:
            raise bridge.BridgeError(
                "export_incomplete", "Autopsy returned %d of %d bytes." % (total, size))
        state["sha256"] = "".join(["%02x" % (value & 0xff) for value in digest.digest()])

        # Set only if Autopsy's own hash module has already processed the file.
        recorded = item.getSha256Hash()
        if recorded and recorded.lower() != state["sha256"]:
            raise bridge.BridgeError(
                "sha256_differs_from_case", "The SHA-256 differs from the one in the case.")

    def _clean(self, base, work):
        try:
            bridge.clean_work_dir(base.getPath(), work.getPath())
        except bridge.BridgeError as error:
            self.logger.log(Level.WARNING, error.message)
            self._message(IngestMessage.MessageType.WARNING,
                          "Temporary files were not removed", error.message)

    def _allocation(self, item):
        if item.isMetaFlagSet(TskData.TSK_FS_META_FLAG_ENUM.UNALLOC):
            return "Unallocated (deleted). The content may have been overwritten."
        if item.isMetaFlagSet(TskData.TSK_FS_META_FLAG_ENUM.ALLOC):
            return "Allocated"
        return "Not determined"

    # Blackboard -------------------------------------------------------------

    def _import(self, item, results, counts):
        """Add results that are not in the case yet, then post them together."""
        existing = {}
        added = ArrayList()
        try:
            for (type_name, display_name), attributes in results:
                self._check_cancelled()
                artifact_type = self._artifact_type(type_name, display_name)
                if type_name not in existing:
                    existing[type_name] = self._existing_keys(item, artifact_type)
                key = bridge.key_of(attributes)
                counted = bridge.counted_as(type_name)
                if key in existing[type_name]:
                    if counted:
                        counts["old " + counted] += 1
                    continue
                values = ArrayList()
                for name, value in attributes:
                    values.add(self._attribute(name, value))
                added.add(item.newDataArtifact(artifact_type, values))
                existing[type_name].add(key)
                if counted:
                    counts["new " + counted] += 1
        finally:
            if not added.isEmpty():
                self.blackboard.postArtifacts(
                    added, MODULE_NAME, Long.valueOf(self.context.getJobId()))

    def _artifact_type(self, name, display_name):
        if name not in self.types:
            self.types[name] = self.blackboard.getOrAddArtifactType(
                name, display_name, BlackboardArtifact.Category.DATA_ARTIFACT)
        return self.types[name]

    def _attribute(self, name, value):
        kind, display_name = bridge.ATTRIBUTE_TYPES[name]
        if name not in self.types:
            if display_name is None:
                self.types[name] = self.blackboard.getAttributeType(name)
            else:
                value_types = BlackboardAttribute.TSK_BLACKBOARD_ATTRIBUTE_VALUE_TYPE
                self.types[name] = self.blackboard.getOrAddAttributeType(
                    name, value_types.LONG if kind == "long" else value_types.STRING, display_name)
        if kind == "long":
            value = Long.valueOf(value)
        return BlackboardAttribute(self.types[name], MODULE_NAME, value)

    def _existing_keys(self, item, artifact_type):
        key_type = self._attribute("CORROBORA_RECORD_KEY", "").getAttributeType()
        keys = set()
        for artifact in item.getArtifacts(artifact_type.getTypeID()):
            attribute = artifact.getAttribute(key_type)
            if attribute is not None:
                keys.add(attribute.getValueString())
        return keys

    # Reporting --------------------------------------------------------------

    def _summarize(self, found, examined, skipped, counts, cancelled):
        full = counts["not recorded"] > 0 and is_full(self.case_folder)
        problems, subject, details = bridge.closing_message(
            found, examined, skipped, counts, cancelled, full)
        self.logger.log(Level.WARNING if problems else Level.INFO, details)
        kind = IngestMessage.MessageType.WARNING if problems else IngestMessage.MessageType.INFO
        self._message(kind, subject, details)

    def _message(self, kind, subject, details):
        IngestServices.getInstance().postMessage(
            IngestMessage.createMessage(kind, MODULE_NAME, subject, details))
