"""
Flash Engine — orchestrates device operations.

Operations must report success only when the protocol layer confirms completion.
Unsupported transport operations fail closed rather than simulating success.
"""
import os
import tempfile
from enum import Enum, auto
from typing import Optional

from PyQt5.QtCore import QObject, pyqtSignal, QThread

from core.mtk_protocol import MTKProtocol
from core.partition_manager import ScatterParser, Partition
from utils.logger import get_logger

log = get_logger("flash")


class OpType(Enum):
    FLASH_SCATTER = auto()
    FLASH_SINGLE = auto()
    BACKUP_ALL = auto()
    BACKUP_SINGLE = auto()
    FORMAT_PART = auto()
    FORMAT_ALL = auto()
    READ_EFUSE = auto()
    WRITE_EFUSE = auto()
    SEND_PAYLOAD = auto()
    FRP_BYPASS = auto()
    UNLOCK_BL = auto()
    NVRAM_READ = auto()
    NVRAM_WRITE = auto()
    MEM_TEST = auto()
    POWER_OFF = auto()
    WD_RESET = auto()


class FlashWorker(QThread):
    """Run one operation in a worker thread and report its actual outcome."""

    progress = pyqtSignal(int, int, str)
    status = pyqtSignal(str)
    finished = pyqtSignal(bool, str)
    log_msg = pyqtSignal(str, str)

    def __init__(self, protocol: MTKProtocol, op: OpType, params: dict):
        super().__init__()
        self._proto = protocol
        self._op = op
        self._params = params
        self._abort = False

    def abort(self):
        self._abort = True

    def run(self):
        try:
            self._dispatch()
        except Exception as exc:
            log.exception("Operation %s failed", self._op.name)
            self.finished.emit(False, f"Operation failed: {exc}")

    def _dispatch(self):
        dispatch = {
            OpType.FLASH_SCATTER: self._op_flash_scatter,
            OpType.FLASH_SINGLE: self._op_flash_single,
            OpType.BACKUP_ALL: self._op_backup_all,
            OpType.BACKUP_SINGLE: self._op_backup_single,
            OpType.FORMAT_PART: self._op_format_part,
            OpType.FORMAT_ALL: self._op_format_all,
            OpType.FRP_BYPASS: self._op_frp_bypass,
            OpType.SEND_PAYLOAD: self._op_send_payload,
            OpType.UNLOCK_BL: self._op_unlock_bl,
            OpType.NVRAM_READ: self._op_nvram_read,
            OpType.MEM_TEST: self._op_mem_test,
            OpType.POWER_OFF: self._op_power_off,
            OpType.WD_RESET: self._op_wd_reset,
        }
        operation = dispatch.get(self._op)
        if operation is None:
            self.finished.emit(False, f"Unsupported operation: {self._op}")
            return
        operation()

    def _op_flash_scatter(self):
        parser: ScatterParser = self._params.get("parser")
        if parser is None:
            self.finished.emit(False, "No scatter file loaded.")
            return

        partitions = parser.get_downloadable()
        if not partitions:
            self.finished.emit(False, "No partitions are selected for download.")
            return

        # Complete preflight before writing anything. A missing image must not
        # turn a multi-partition flash into a partially applied firmware set.
        total_bytes = 0
        for part in partitions:
            if not part.name or part.physical_start < 0 or part.size < 0:
                self.finished.emit(False, f"Invalid partition metadata: {part.name!r}")
                return
            if not part.has_file:
                self.finished.emit(
                    False, f"Required image for {part.name} is missing: {part.file_name or '(not set)'}"
                )
                return
            file_size = os.path.getsize(part.file_name)
            if part.size and file_size > part.size:
                self.finished.emit(
                    False,
                    f"Image for {part.name} is too large ({file_size} bytes; partition {part.size} bytes).",
                )
                return
            if file_size == 0:
                self.finished.emit(False, f"Image for {part.name} is empty.")
                return
            total_bytes += file_size

        done_bytes = 0
        self._log("info", f"Starting scatter flash preflight passed for {len(partitions)} partitions")
        self.status.emit("Flashing firmware…")

        for index, part in enumerate(partitions):
            if self._abort:
                self.finished.emit(False, f"Flash aborted after {index} of {len(partitions)} partitions.")
                return

            label = f"[{index + 1}/{len(partitions)}] {part.name}"
            self.status.emit(f"Flashing {part.name}…")
            self._log("info", f"Writing {part.name} at {part.start_hex} ({part.size_human})")

            with open(part.file_name, "rb") as image_file:
                data = image_file.read()

            def progress(current, total, offset=done_bytes, item_label=label):
                if total > 0:
                    self.progress.emit(
                        min(offset + current, total_bytes),
                        total_bytes,
                        f"{item_label} {current * 100 // total}%",
                    )

            if not self._proto.write_partition(part.physical_start, data, progress):
                self.finished.emit(False, f"Write failed for partition {part.name}.")
                return

            done_bytes += len(data)

        self.finished.emit(True, f"Flash completed: {len(partitions)} partitions written.")

    def _op_flash_single(self):
        part: Partition = self._params.get("partition")
        file_path = self._params.get("file_path", "")
        if part is None or not file_path:
            self.finished.emit(False, "Missing partition or image path.")
            return
        if not os.path.isfile(file_path) or os.path.getsize(file_path) == 0:
            self.finished.emit(False, "Image file is missing or empty.")
            return
        if part.physical_start < 0 or part.size < 0:
            self.finished.emit(False, f"Invalid partition metadata: {part.name}")
            return

        image_size = os.path.getsize(file_path)
        if part.size and image_size > part.size:
            self.finished.emit(False, f"Image is larger than partition {part.name}.")
            return

        self.status.emit(f"Flashing {part.name}…")
        with open(file_path, "rb") as image_file:
            data = image_file.read()

        def progress(current, total):
            self.progress.emit(current, total, f"Flashing {part.name}")

        ok = self._proto.write_partition(part.physical_start, data, progress)
        self.finished.emit(bool(ok), f"{'Write completed' if ok else 'Write failed'}: {part.name}")

    def _op_backup_all(self):
        parser: ScatterParser = self._params.get("parser")
        out_dir = self._params.get("out_dir", "")
        if parser is None or not out_dir:
            self.finished.emit(False, "Missing scatter data or output directory.")
            return

        parts = [part for part in parser.partitions if part.size > 0]
        if not parts:
            self.finished.emit(False, "No partitions with a known size are available.")
            return

        os.makedirs(out_dir, exist_ok=True)
        completed = 0
        for part in parts:
            if self._abort:
                self.finished.emit(False, f"Backup aborted after {completed} of {len(parts)} partitions.")
                return
            if not part.name or part.physical_start < 0 or part.size < 0:
                self.finished.emit(False, f"Invalid partition metadata: {part.name!r}")
                return

            output_path = os.path.join(out_dir, f"{part.name}.bin")
            self.status.emit(f"Backing up {part.name}…")
            data = self._proto.read_partition(part.physical_start, part.size)
            if len(data) != part.size:
                self.finished.emit(
                    False,
                    f"Incomplete backup for {part.name}: expected {part.size} bytes, received {len(data)}.",
                )
                return

            fd, temporary_path = tempfile.mkstemp(prefix=f".{part.name}.", suffix=".tmp", dir=out_dir)
            try:
                with os.fdopen(fd, "wb") as output_file:
                    output_file.write(data)
                    output_file.flush()
                    os.fsync(output_file.fileno())
                os.replace(temporary_path, output_path)
            except Exception:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass
                raise
            completed += 1
            self.progress.emit(completed, len(parts), f"Backed up {part.name}")

        self.finished.emit(True, f"Backup completed: {completed} partitions saved to {out_dir}")

    def _op_backup_single(self):
        part: Partition = self._params.get("partition")
        output_path = self._params.get("out_path", "")
        if part is None or not output_path:
            self.finished.emit(False, "Missing partition or output path.")
            return
        if part.size <= 0 or part.physical_start < 0:
            self.finished.emit(False, f"Invalid partition metadata: {part.name}")
            return

        self.status.emit(f"Backing up {part.name}…")
        data = self._proto.read_partition(part.physical_start, part.size)
        if len(data) != part.size:
            self.finished.emit(
                False,
                f"Incomplete backup for {part.name}: expected {part.size} bytes, received {len(data)}.",
            )
            return

        parent = os.path.dirname(os.path.abspath(output_path))
        os.makedirs(parent, exist_ok=True)
        fd, temporary_path = tempfile.mkstemp(prefix=".mtk-backup-", suffix=".tmp", dir=parent)
        try:
            with os.fdopen(fd, "wb") as output_file:
                output_file.write(data)
                output_file.flush()
                os.fsync(output_file.fileno())
            os.replace(temporary_path, output_path)
        except Exception:
            try:
                os.unlink(temporary_path)
            except OSError:
                pass
            raise
        self.finished.emit(True, f"Backup saved: {output_path} ({len(data)} bytes)")

    def _op_format_part(self):
        name = self._params.get("name", "")
        if not name:
            self.finished.emit(False, "No partition name supplied.")
            return
        ok = self._proto.format_partition(name)
        self.finished.emit(bool(ok), f"Format {'completed' if ok else 'failed'}: {name}")

    def _op_format_all(self):
        names = ["userdata", "cache", "metadata"]
        completed = []
        for name in names:
            if self._abort:
                self.finished.emit(False, f"Format aborted after: {', '.join(completed) or 'no partitions'}.")
                return
            self.status.emit(f"Formatting {name}…")
            if not self._proto.format_partition(name):
                self.finished.emit(
                    False,
                    f"Formatting stopped at {name}; completed before failure: {', '.join(completed) or 'none'}.",
                )
                return
            completed.append(name)
        self.finished.emit(True, f"Format completed for: {', '.join(completed)}.")

    def _op_frp_bypass(self):
        self.finished.emit(
            False,
            "FRP removal is not implemented as a supported operation. Use the device manufacturer's account-recovery process.",
        )

    def _op_send_payload(self):
        path = self._params.get("payload_path", "")
        if not path or not os.path.isfile(path):
            self.finished.emit(False, "Payload file not found.")
            return
        if os.path.getsize(path) == 0:
            self.finished.emit(False, "Payload file is empty.")
            return
        with open(path, "rb") as payload_file:
            payload = payload_file.read()
        self.status.emit(f"Sending payload ({len(payload)} bytes)…")
        ok = self._proto.send_payload(payload)
        self.finished.emit(bool(ok), "Payload transport acknowledged." if ok else "Payload transfer failed or was not acknowledged.")

    def _op_unlock_bl(self):
        self.finished.emit(
            False,
            "Bootloader unlocking is not implemented here. Use the manufacturer's supported unlock flow and fastboot confirmation.",
        )

    def _op_nvram_read(self):
        self.finished.emit(
            False,
            "NVRAM backup is unavailable until a verified partition map and supported DA read transport are implemented.",
        )

    def _op_mem_test(self):
        self.finished.emit(
            False,
            "Memory testing is not implemented. No hardware test was performed.",
        )

    def _op_power_off(self):
        ok = self._proto.power_off()
        self.finished.emit(bool(ok), "Power-off command sent." if ok else "Power-off command failed.")

    def _op_wd_reset(self):
        ok = self._proto.watchdog_reset()
        self.finished.emit(bool(ok), "Reset command sent." if ok else "Reset command failed.")

    def _log(self, level: str, message: str):
        self.log_msg.emit(level, message)


class FlashEngine(QObject):
    """High-level API consumed by UI tabs."""

    operation_started = pyqtSignal(str)
    operation_finished = pyqtSignal(bool, str)
    progress_updated = pyqtSignal(int, int, str)
    status_updated = pyqtSignal(str)
    log_message = pyqtSignal(str, str)

    def __init__(self, protocol: MTKProtocol):
        super().__init__()
        self._proto = protocol
        self._worker: Optional[FlashWorker] = None

    @property
    def is_busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def run(self, op: OpType, params: dict):
        if self.is_busy:
            log.warning("Operation already in progress.")
            return
        self._worker = FlashWorker(self._proto, op, params)
        self._worker.progress.connect(self.progress_updated)
        self._worker.status.connect(self.status_updated)
        self._worker.log_msg.connect(self.log_message)
        self._worker.finished.connect(self._on_finished)
        self._worker.finished.connect(lambda ok, msg: self.operation_finished.emit(ok, msg))
        self.operation_started.emit(op.name)
        self._worker.start()

    def abort(self):
        if self._worker:
            self._worker.abort()

    def _on_finished(self, ok: bool, message: str):
        log.info("Operation %s: %s", "succeeded" if ok else "failed", message)
