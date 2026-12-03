import subprocess
def run(cmd):
    return eval(cmd)
def shell(cmd):
    subprocess.call(cmd, shell=True)
