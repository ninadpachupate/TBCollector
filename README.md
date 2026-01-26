# PLC to ThingsBoard Data Collector

A Python-based Industrial IoT data ingestion service that reads real-time data from a PLC using Modbus TCP and publishes telemetry to ThingsBoard via MQTT.

## Overview
This project demonstrates a complete OT-to-IT data pipeline:

PLC → Python Collector → MQTT → ThingsBoard Dashboard

The collector is designed to be fault-tolerant, configurable, and suitable for continuous industrial operation.

## Features
- Modbus TCP communication with PLC
- Config-driven tag mapping
- Float and integer register handling
- MQTT telemetry publishing to ThingsBoard
- Clean logging and graceful shutdown

## Tech Stack
- Python
- pymodbus (Modbus TCP)
- paho-mqtt
- ThingsBoard

## Architecture
- PLC acts as a data source
- Python service polls configured registers
- Telemetry is published using ThingsBoard MQTT API

## Configuration
All runtime configuration is managed through `config.json`:
- PLC IP, port, unit ID
- ThingsBoard host and device token
- Polling interval
- Tag definitions

## How to Run
### Prerequisites
- Python 3.9 or higher
- Access to a PLC supporting Modbus TCP (Ethernet cable is recommended)
- A ThingsBoard instance and device access token

### Steps

1. Clone the repository
```bash
git clone https://github.com/<your-username>/TBCollector.git
cd TBCollector

## Use Cases
- Industrial IoT data collection
- PLC telemetry streaming
- Dashboarding and monitoring
- Edge-to-cloud integration

## Future Enhancements
- OPC-UA support
- TLS certificate-based MQTT
- Dockerized deployment
- Historian integration (Canary / OSI PI)


