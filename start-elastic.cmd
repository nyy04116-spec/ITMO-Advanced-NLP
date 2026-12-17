@echo off
setlocal
cd /d "%~dp0"
if not defined ES_HOME set "ES_HOME=%CD%\..\..\work\elasticsearch-8.17.4"
if not exist "%ES_HOME%\bin\elasticsearch.bat" (
  echo Set ES_HOME to the extracted Elasticsearch 8.17.4 directory.
  exit /b 1
)
set "ES_JAVA_OPTS=-Xms512m -Xmx512m -XX:ActiveProcessorCount=4"
call "%ES_HOME%\bin\elasticsearch.bat" -Ediscovery.type=single-node -Expack.security.enabled=false -Expack.ml.enabled=false -Enetwork.host=127.0.0.1 -Ehttp.port=19200 -Etransport.port=19300 -Eingest.geoip.downloader.enabled=false -Ecluster.routing.allocation.disk.watermark.low=12gb -Ecluster.routing.allocation.disk.watermark.high=10gb -Ecluster.routing.allocation.disk.watermark.flood_stage=6gb
