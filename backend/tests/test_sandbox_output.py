"""Real pipe/tar decoding exercises collection size and extraction path boundaries."""
import base64,io,subprocess,sys,tarfile
import pytest
from app.runtime import sandbox


def stream(monkeypatch,raw):
    original=subprocess.Popen
    def process(args,**kwargs):
        assert args[:2]==['docker','exec']
        return original([sys.executable,'-c',"import base64,sys;sys.stdout.buffer.write(base64.b64decode(sys.argv[1]))",base64.b64encode(raw).decode()],**kwargs)
    monkeypatch.setattr(sandbox.subprocess,'Popen',process)


def archive(name,content):
    buffer=io.BytesIO()
    with tarfile.open(fileobj=buffer,mode='w') as output:
        info=tarfile.TarInfo(name);info.size=len(content);output.addfile(info,io.BytesIO(content))
    return buffer.getvalue()


def test_valid_evidence_roundtrip(monkeypatch,tmp_path):
    stream(monkeypatch,archive('nested/evidence.txt',b'evidence'))
    result=sandbox.copy_output('fixture',tmp_path)
    assert result==[tmp_path/'nested/evidence.txt'] and result[0].read_bytes()==b'evidence'


@pytest.mark.parametrize('name', ['../outside', '/outside'])
def test_tar_path_escape_rejected(monkeypatch,tmp_path,name):
    stream(monkeypatch,archive(name,b'bad'))
    with pytest.raises(RuntimeError,match='产物路径非法'):sandbox.copy_output('fixture',tmp_path)
    assert list(tmp_path.iterdir())==[]


def test_stream_byte_cap_stops_before_extraction(monkeypatch,tmp_path):
    monkeypatch.setattr(sandbox,'MAX_OUTPUT',1024)
    stream(monkeypatch,b'x'*4096)
    with pytest.raises(RuntimeError,match='产物超过'):sandbox.copy_output('fixture',tmp_path)
    assert list(tmp_path.iterdir())==[]
