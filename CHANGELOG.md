# Changelog for nats-python

## 0.10.0 (20XX-XX-XX)

## 0.9.0 (2026-12-31)

- Fixed import with recent versions of setuptools by replacing `pkg_resources` with `importlib.metadata`, #30
- Fixed `request` when other subscriptions receive messages before the reply, #32 by @Mirochill
- Fixed `close` and `reconnect` when the server has already dropped the connection, #28
- Fixed connection to IPv6 addresses and to URLs without a port
- Fixed duplicate inbox identifiers
- Added server response to error messages; exported `NATSReadSocketError`
- Added Python 3.10 - 3.15 support, dropped Python 3.6 - 3.9

## 0.8.0 (2020-06-21)

- Added TSL support, #13 by @nineinchnick

## 0.7.0 (2020-02-15)

- Fixed issue when threads are blocked on close while reading, #11 by @richard78917

## 0.6.0 (2020-01-08)

- Added Python 3.8.* support, #10

## 0.5.0 (2019-08-27)

- Fixed passing of subscription queue name to the NATS server, #3

## 0.4.0 (2018-09-24)

- Use `BytesIO` as read buffer

## 0.3.0 (2018-09-21)

- Improved receive messages logic
- Fixed regex deprecation warnings

## 0.2.0 (2018-09-01)

- Changed subscription ID generation logic from `nuid` to `int`

## 0.1.0 (2018-08-30)

- Initial implementation
