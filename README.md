# Net With Vision
<img width="1234" height="1486" alt="2026-12-14_12-42" src="https://github.com/user-attachments/assets/1f35aeed-9ed8-4a5d-9108-361b07c4512a" />

A lightweight Python library for transmitting OpenCV frames over a network using **TCP or UDP**.

`net_with_vision` allows you to stream video frames between devices without having to manually implement socket communication, frame encoding, packet handling, or decoding.

It also supports optional model inference on the receiving side, allowing incoming frames to be processed before being returned or displayed.

## Features

- TCP and UDP communication protocols.
- Automatic server initialization.
- JPEG frame encoding and decoding.
- Frame transmission between devices over a network.
- Optional real-time model inference on received frames.
- Optional OpenCV window display.
- Single-frame retrieval or continuous streaming.
- Automatic client discovery for UDP.
- Threaded server handling.
- Multiple independent server instances using different IP/port configurations.

## Installation

### Requirements

- Python 3.8+
- OpenCV
- NumPy

Install the dependencies:

```bash
pip install opencv-python numpy
```

Place `net_with_vision.py` in your project and import the required functions.

## Communication Protocols

The library supports two communication protocols:

### TCP

TCP provides reliable, connection-oriented communication.

- Establishes a TCP server automatically.
- Accepts incoming client connections.
- Transmits JPEG-encoded frames.
- Uses a 4-byte frame-length header to identify individual frames.
- Handles frame transmission through background threads.

TCP is useful when reliable frame delivery is important.

### UDP

UDP provides connectionless communication with lower communication overhead.

- Establishes a UDP server automatically.
- Detects clients through HELLO messages.
- Tracks discovered clients.
- Removes inactive clients after 10 seconds.
- Supports sending frames to explicitly specified clients.
- Encodes frames as JPEG before transmission.

UDP is useful when low-latency video streaming is preferred over guaranteed packet delivery.

## Server Initialization

You do not need to manually create, bind, listen on, or manage sockets.

The server is initialized automatically when the corresponding sending function is called for the first time.

The library maintains its server instances internally, reusing an existing server when the same configuration is requested.

For TCP, the server starts background threads for accepting connections and transmitting frames.

For UDP, the server starts a background thread for receiving client discovery messages.

## API Reference

### 1. UDP_with_vision()
<img width="1234" height="1486" alt="2026-12-14_12-42" src="https://github.com/user-attachments/assets/e73cace7-ea58-4054-8f85-326af00f7d5f" />

Transmits an OpenCV frame to connected or discovered UDP clients.

**Parameters**

| Parameter | Type | Description |
|---|---|---|
| `frm` | NumPy array | OpenCV frame to transmit. |
| `server_ip` | str | IP address on which the server binds. |
| `server_port` | int | UDP server port. |
| `reuse_address` | bool | Enables `SO_REUSEADDR` when creating the socket. |
| `client_ip` | str | Optional explicit destination client IP. |
| `client_port` | int | Optional explicit destination client port. |

**Returns**

- `None` if the supplied frame is `None`.
- The original frame if encoding fails or transmission preparation cannot proceed.
- The original frame after transmission is attempted.

**Frame encoding**

Frames are encoded as JPEG with a quality setting of 60.

If the encoded frame exceeds the maximum UDP payload size, the library attempts to resize it to half its original width and height and encode it again at quality 50.

If the resulting payload is still too large, the frame is not transmitted.

### 2. TCP_with_vision()
<img width="1694" height="1460" alt="2026-12-14_12-41" src="https://github.com/user-attachments/assets/96411df7-f822-479f-8f07-d80694ae53fd" />

Transmits an OpenCV frame to a connected TCP client.

**Parameters**

| Parameter | Type | Description |
|---|---|---|
| `frm` | NumPy array | OpenCV frame to transmit. |
| `server_ip` | str | IP address on which the server binds. |
| `server_port` | int | TCP server port. |
| `reuse_port` | bool | Enables `SO_REUSEADDR` when creating the socket. |

**Returns**

- `None` if the supplied frame is `None`.
- The original frame after the transmission payload is prepared.

**Frame encoding**

Frames are encoded as JPEG before transmission.

TCP uses a 4-byte network-order unsigned integer to specify the length of each encoded frame, followed by the actual JPEG payload.

The server maintains the latest pending frame rather than queuing every frame.

### 3. UDP_with_vision_Client()
<img width="1690" height="708" alt="2026-12-14_12-44" src="https://github.com/user-attachments/assets/f5b096e1-b1c3-4f92-8b03-222744ab2f54" />

Receives frames from a UDP server.

**Parameters**

| Parameter | Type | Default | Description |
|---|---|---|---|
| `server_ip` | str | Required | IP address of the UDP server. |
| `server_port` | int | Required | UDP server port. |
| `model` | Any | `None` | Optional inference model. |
| `window_name` | str | `""` | OpenCV window title. |
| `once` | bool | `False` | Controls single-frame or continuous retrieval. |

**Returns**

A decoded OpenCV frame as a NumPy array, or `None` when no frame is available or decoding fails.

When a model is supplied, the received frame is passed to:

```python
results = model(frame, verbose=False)
frame = results[0].plot()
```

The processed frame is then returned.

**Retrieval modes**

- `once=True`: Attempts to receive one frame and returns it. If no frame arrives before the socket timeout, returns `None`.
- `once=False`: Continuously receives and processes frames until the loop exits. Returns the last successfully received frame when the loop terminates.

When `window_name` is supplied, frames are displayed using OpenCV. Press `q` to exit the display loop.

### 4. TCP_with_vision_Client()
<img width="1864" height="1296" alt="2026-12-14_12-40" src="https://github.com/user-attachments/assets/69220a97-767a-4e5b-92b8-2c69d389dbb8" />

Receives frames from a TCP server.

**Parameters**

| Parameter | Type | Default | Description |
|---|---|---|---|
| `server_ip` | str | Required | IP address of the TCP server. |
| `server_port` | int | Required | TCP server port. |
| `model` | Any | `None` | Optional inference model. |
| `window_name` | str | `""` | OpenCV window title. |
| `once` | bool | `False` | Controls single-frame or continuous retrieval. |

**Returns**

A decoded OpenCV frame as a NumPy array, or `None` when receiving or decoding fails.

The client reads the 4-byte frame-length header first, then receives the complete JPEG payload.

If a model is supplied, inference is performed on the decoded frame before it is returned or displayed.

**Retrieval modes**

- `once=True`: Attempts to receive one complete frame and returns it.
- `once=False`: Continuously receives and processes frames until the loop exits. Returns the last successfully received frame when the loop terminates.

When `window_name` is supplied, frames are displayed using OpenCV. Press `q` to exit the display loop.

## Model Integration

The receiving functions accept an optional `model` parameter.

This allows you to integrate an inference model directly into the receiving pipeline without implementing a separate frame-processing stage.

The model must support the following calling interface:

```python
results = model(frame, verbose=False)
```

And provide a plotting method through its first result:

```python
results[0].plot()
```

For example, models compatible with the Ultralytics prediction interface can be supplied directly.

If no model is provided, the library simply decodes and returns the received frame.

## Important Notes

- Frames are transmitted as JPEG images, not raw NumPy arrays.
- The receiving side reconstructs frames as OpenCV BGR images.
- Both devices must be able to communicate over the network.
- The selected server port must be accessible through the host firewall.
- TCP and UDP require separate server instances and matching client configurations.
- UDP does not guarantee packet delivery or ordering.
- TCP accepts a new connection by replacing the previously connected client.
- UDP clients are discovered through HELLO messages and expire after 10 seconds of inactivity.
- UDP supports an optional explicit destination through `client_ip` and `client_port`.
- Continuous client retrieval is blocking until the receiving loop exits.
- OpenCV display is optional; leaving `window_name` empty disables the display window.



Specify your preferred license when publishing or distributing this library.
