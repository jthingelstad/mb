"""Tests for configuration loading and saving."""

from unittest.mock import patch

from mb.config import (
    clear_all_named_checkpoints,
    clear_named_checkpoint,
    get_checkpoint,
    get_former_hosts,
    get_named_checkpoint,
    get_token,
    get_username,
    list_named_checkpoints,
    save_checkpoint,
    save_config,
    save_named_checkpoint,
)


class TestGetToken:
    def test_env_var_takes_precedence(self, tmp_path, monkeypatch):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        (config_dir / "config.toml").write_text('token = "file-token"\n')

        monkeypatch.setenv("MB_TOKEN", "env-token")
        with patch("mb.config.CONFIG_FILE", config_dir / "config.toml"):
            assert get_token() == "env-token"

    def test_falls_back_to_file(self, tmp_path, monkeypatch):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        (config_dir / "config.toml").write_text('token = "file-token"\n')

        monkeypatch.delenv("MB_TOKEN", raising=False)
        with patch("mb.config.CONFIG_FILE", config_dir / "config.toml"):
            assert get_token() == "file-token"

    def test_returns_none_when_missing(self, tmp_path, monkeypatch):
        monkeypatch.delenv("MB_TOKEN", raising=False)
        with patch("mb.config.CONFIG_FILE", tmp_path / "nonexistent.toml"):
            assert get_token() is None


class TestSaveConfig:
    def test_creates_config_file(self, tmp_path):
        config_dir = tmp_path / ".config" / "mb"
        config_file = config_dir / "config.toml"
        with patch("mb.config.CONFIG_DIR", config_dir), patch("mb.config.CONFIG_FILE", config_file):
            save_config(token="my-token", username="testuser")
            content = config_file.read_text()
            assert 'token = "my-token"' in content
            assert 'username = "testuser"' in content


class TestGetUsername:
    def test_returns_username(self, tmp_path):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        (config_dir / "config.toml").write_text('token = "t"\nusername = "testuser"\n')
        with patch("mb.config.CONFIG_FILE", config_dir / "config.toml"):
            assert get_username() == "testuser"


class TestCheckpoint:
    def test_a_non_numeric_checkpoint_is_a_config_error_naming_the_key(self, tmp_path):
        import pytest

        from mb.config import ConfigError

        config_file = tmp_path / "config.toml"
        config_file.write_text(
            '[default]\ntoken = "t"\ncheckpoint = "abc"\ncatchup_checkpoint = "x"\n'
        )
        with patch("mb.config.CONFIG_FILE", config_file):
            with pytest.raises(ConfigError, match="non-numeric checkpoint"):
                get_checkpoint()
            with pytest.raises(ConfigError, match="catchup_checkpoint"):
                get_named_checkpoint("catchup")
            with pytest.raises(ConfigError, match="non-numeric"):
                list_named_checkpoints()

    def test_get_checkpoint_returns_none_when_missing(self, tmp_path):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        (config_dir / "config.toml").write_text('[default]\ntoken = "t"\n')
        with patch("mb.config.CONFIG_FILE", config_dir / "config.toml"):
            assert get_checkpoint() is None

    def test_get_checkpoint_returns_int(self, tmp_path):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        (config_dir / "config.toml").write_text('[default]\ntoken = "t"\ncheckpoint = 85444200\n')
        with patch("mb.config.CONFIG_FILE", config_dir / "config.toml"):
            assert get_checkpoint() == 85444200

    def test_save_checkpoint(self, tmp_path):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        config_file = config_dir / "config.toml"
        config_file.write_text('[default]\ntoken = "t"\nusername = "testuser"\n')
        with patch("mb.config.CONFIG_DIR", config_dir), patch("mb.config.CONFIG_FILE", config_file):
            save_checkpoint(85444200)
            assert get_checkpoint() == 85444200
            # Token should still be present
            content = config_file.read_text()
            assert "token" in content

    def test_save_checkpoint_named_profile(self, tmp_path):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        config_file = config_dir / "config.toml"
        config_file.write_text('[default]\ntoken = "t"\n\n[work]\ntoken = "w"\n')
        with patch("mb.config.CONFIG_DIR", config_dir), patch("mb.config.CONFIG_FILE", config_file):
            save_checkpoint(12345, profile="work")
            assert get_checkpoint(profile="work") == 12345
            assert get_checkpoint(profile="default") is None

    def test_named_heartbeat_checkpoint(self, tmp_path):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        config_file = config_dir / "config.toml"
        config_file.write_text('[default]\ntoken = "t"\nusername = "testuser"\n')
        with patch("mb.config.CONFIG_DIR", config_dir), patch("mb.config.CONFIG_FILE", config_file):
            save_named_checkpoint("heartbeat", 20004)
            assert get_named_checkpoint("heartbeat") == 20004
            assert get_checkpoint() is None

    def test_list_named_checkpoints(self, tmp_path):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        config_file = config_dir / "config.toml"
        config_file.write_text(
            "[default]\n"
            'token = "t"\n'
            "checkpoint = 100\n"
            "heartbeat_checkpoint = 200\n"
            "inbox_checkpoint = 300\n"
        )
        with patch("mb.config.CONFIG_FILE", config_file):
            assert list_named_checkpoints() == {
                "timeline": 100,
                "heartbeat": 200,
                "inbox": 300,
            }

    def test_clear_named_checkpoint(self, tmp_path):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        config_file = config_dir / "config.toml"
        config_file.write_text('[default]\ntoken = "t"\nheartbeat_checkpoint = 200\n')
        with patch("mb.config.CONFIG_DIR", config_dir), patch("mb.config.CONFIG_FILE", config_file):
            assert clear_named_checkpoint("heartbeat") is True
            assert get_named_checkpoint("heartbeat") is None
            assert 'token = "t"' in config_file.read_text()

    def test_clear_all_named_checkpoints(self, tmp_path):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        config_file = config_dir / "config.toml"
        config_file.write_text(
            "[default]\n"
            'token = "t"\n'
            "checkpoint = 100\n"
            "heartbeat_checkpoint = 200\n"
            "catchup_checkpoint = 300\n"
        )
        with patch("mb.config.CONFIG_DIR", config_dir), patch("mb.config.CONFIG_FILE", config_file):
            assert clear_all_named_checkpoints() == 3
            assert list_named_checkpoints() == {}
            assert 'token = "t"' in config_file.read_text()


class TestFormerHosts:
    def test_profile_list_is_read_and_survives_a_save(self, tmp_path, monkeypatch):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        path = config_dir / "config.toml"
        path.write_text('[default]\ntoken = "t"\nformer_hosts = ["Old.Example", " "]\n')
        monkeypatch.delenv("MB_FORMER_HOSTS", raising=False)
        with patch("mb.config.CONFIG_FILE", path), patch("mb.config.CONFIG_DIR", config_dir):
            assert get_former_hosts() == ("old.example",)
            save_config("t2", username="you")
            assert get_former_hosts() == ("old.example",)

    def test_env_var_replaces_the_profile_and_can_clear_it(self, tmp_path, monkeypatch):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        path = config_dir / "config.toml"
        path.write_text('[default]\ntoken = "t"\nformer_hosts = ["old.example"]\n')
        with patch("mb.config.CONFIG_FILE", path):
            monkeypatch.setenv("MB_FORMER_HOSTS", "a.example, B.example")
            assert get_former_hosts() == ("a.example", "b.example")
            monkeypatch.setenv("MB_FORMER_HOSTS", "")
            assert get_former_hosts() == ()

    def test_a_value_that_is_not_a_list_is_ignored(self, tmp_path, monkeypatch):
        config_dir = tmp_path / ".config" / "mb"
        config_dir.mkdir(parents=True)
        path = config_dir / "config.toml"
        path.write_text('[default]\ntoken = "t"\nformer_hosts = "old.example"\n')
        monkeypatch.delenv("MB_FORMER_HOSTS", raising=False)
        with patch("mb.config.CONFIG_FILE", path):
            assert get_former_hosts() == ()
