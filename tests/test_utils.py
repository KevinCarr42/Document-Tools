import logging

import pytest

from src.utils import configure_logging, mb


class TestMb:
    def test_zero(self):
        assert mb(0) == "0.00 MB"
    
    def test_one_megabyte(self):
        assert mb(1024 * 1024) == "1.00 MB"
    
    def test_ten_megabytes(self):
        assert mb(10 * 1024 * 1024) == "10.00 MB"
    
    def test_rounds_to_two_decimals(self):
        assert mb(1024 * 1024 + 512 * 1024) == "1.50 MB"
    
    def test_sub_megabyte(self):
        assert mb(256 * 1024) == "0.25 MB"


@pytest.fixture
def clean_app_logger():
    # configure_logging mutates the process-wide "doc_tools" logger; snapshot
    # and restore it so tests don't leak handlers or levels into each other.
    logger = logging.getLogger("doc_tools")
    saved = (logger.handlers[:], logger.level, logger.propagate)
    logger.handlers = []
    yield logger
    logger.handlers, logger.level, logger.propagate = saved


class TestConfigureLogging:
    def test_adds_a_single_handler(self, clean_app_logger):
        configure_logging()
        assert len(clean_app_logger.handlers) == 1
    
    def test_is_idempotent(self, clean_app_logger):
        configure_logging()
        configure_logging()
        assert len(clean_app_logger.handlers) == 1
    
    def test_dev_mode_enables_info_level(self, clean_app_logger, monkeypatch):
        monkeypatch.setenv("DEV_MODE", "1")
        configure_logging()
        assert clean_app_logger.level == logging.INFO
    
    def test_default_is_warning_level(self, clean_app_logger, monkeypatch):
        monkeypatch.delenv("DEV_MODE", raising=False)
        configure_logging()
        assert clean_app_logger.level == logging.WARNING
