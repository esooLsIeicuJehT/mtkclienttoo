import pytest

from core.mtk_protocol import MTKProtocol
from core.partition_manager import Partition, ScatterParser


def test_partition_read_fails_closed_without_da_transport():
    protocol = MTKProtocol()
    with pytest.raises(NotImplementedError, match="Download Agent"):
        protocol.read_partition(0, 4096)


def test_partition_write_fails_closed_without_da_transport():
    protocol = MTKProtocol()
    with pytest.raises(NotImplementedError, match="Download Agent"):
        protocol.write_partition(0, b"test")


def test_partition_format_fails_closed_without_da_transport():
    protocol = MTKProtocol()
    with pytest.raises(NotImplementedError, match="Download Agent"):
        protocol.format_partition("userdata")


def test_scatter_parser_rejects_empty_content():
    parser = ScatterParser()
    assert parser._parse_new_format("") is False
    assert parser.partitions == []


def test_partition_metadata_defaults_are_non_destructive():
    partition = Partition(name="userdata")
    assert partition.physical_start == 0
    assert partition.size == 0
    assert partition.has_file is False
