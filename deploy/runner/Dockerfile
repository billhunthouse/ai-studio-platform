FROM mcr.microsoft.com/playwright/python:v1.64.1-noble
RUN pip install --no-cache-dir playwright==1.64.1 pytest==8.4.2 pillow==12.0.0 bandit==1.8.6 allure-pytest==2.16.2
COPY harness.py /opt/quality/harness.py
ENV PYTHONPATH=/opt/quality PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
USER pwuser
WORKDIR /tmp
ENTRYPOINT ["python", "-m", "pytest", "-p", "no:cacheprovider", "-p", "allure_pytest.plugin", "/input/test_generated.py", "--junitxml=/output/junit.xml", "--alluredir=/output/allure-raw", "-q"]
