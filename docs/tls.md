# Учебный удостоверяющий центр

Команды выполняются из корня репозитория в Linux с OpenSSL. Каталог
`.local/ca` хранит ключ УЦ и его журнал. Nginx получает только каталог
`.local/tls` с сертификатом и ключом сервера.

## Первичное создание

Выполните один раз в новой копии стенда. Если каталог УЦ существует,
сохраните его ключ, сертификат и журнал и переходите к выпуску сертификата
сервера только при необходимости.

```sh
export HELPDESK_CA_DIR="$PWD/.local/ca"
umask 077
if [ ! -e "$HELPDESK_CA_DIR" ]; then
  mkdir -p "$HELPDESK_CA_DIR/issued"
  touch "$HELPDESK_CA_DIR/index.txt"
  printf '1000\n' > "$HELPDESK_CA_DIR/serial"
  printf '1000\n' > "$HELPDESK_CA_DIR/crlnumber"
  openssl req -new -x509 -newkey rsa:3072 -nodes -days 365 \
    -subj '/CN=Helpdesk training CA' -config infra/tls/openssl-ca.cnf \
    -extensions ca_cert -keyout "$HELPDESK_CA_DIR/ca.key" -out "$HELPDESK_CA_DIR/ca.crt"
fi
mkdir -p .local/tls
```

Для первого выпуска и последующих замен создайте новый ключ и запрос.
Конфигурация выдаёт сертификат для `localhost`, `127.0.0.1` и
`helpdesk.test`. Для другого имени измените SAN в конфигурации перед выпуском.

```sh
export HELPDESK_CA_DIR="$PWD/.local/ca"
umask 077
openssl req -new -newkey rsa:2048 -nodes -subj '/CN=helpdesk.test' \
  -keyout .local/tls/server.next.key -out "$HELPDESK_CA_DIR/server.csr"
openssl ca -batch -notext -config infra/tls/openssl-ca.cnf -extensions server_cert \
  -in "$HELPDESK_CA_DIR/server.csr" -out .local/tls/server.next.crt
openssl verify -purpose sslserver -verify_hostname localhost \
  -CAfile "$HELPDESK_CA_DIR/ca.crt" .local/tls/server.next.crt
sudo chgrp 101 .local/tls .local/tls/server.next.key .local/tls/server.next.crt
chmod 750 .local/tls
chmod 640 .local/tls/server.next.key .local/tls/server.next.crt
mv .local/tls/server.next.key .local/tls/server.key
mv .local/tls/server.next.crt .local/tls/server.crt
```

Для первого запуска используйте `docker compose up -d --build --wait`.
При замене сначала проверьте конфигурацию, затем перечитайте сертификат.

```sh
docker compose exec nginx nginx -t
docker compose exec nginx nginx -s reload
curl -fsS --retry 4 --retry-all-errors --retry-delay 1 \
  --cacert "$HELPDESK_CA_DIR/ca.crt" https://localhost:8443/
openssl s_client -connect 127.0.0.1:8443 -servername localhost \
  -CAfile "$HELPDESK_CA_DIR/ca.crt" -verify_return_error </dev/null |
  openssl x509 -noout -serial -dates
```

`nginx -s reload` возвращается после отправки сигнала. Проверка HTTPS
с несколькими попытками ждёт, пока новые процессы Nginx начнут отдавать
заменённый сертификат.

## Отзыв

Перед заменой сохраните публичный сертификат, который предстоит отозвать,
в `$HELPDESK_CA_DIR/revoked-server.crt`. Затем выпустите и установите новую
пару по инструкции выше. Обновите список отзыва и передайте его вместе
с сертификатом УЦ проверяющим клиентам.

```sh
openssl ca -config infra/tls/openssl-ca.cnf \
  -revoke "$HELPDESK_CA_DIR/revoked-server.crt" -crl_reason keyCompromise
openssl ca -config infra/tls/openssl-ca.cnf -gencrl -out "$HELPDESK_CA_DIR/ca.crl"
openssl verify -crl_check -CAfile "$HELPDESK_CA_DIR/ca.crt" \
  -CRLfile "$HELPDESK_CA_DIR/ca.crl" "$HELPDESK_CA_DIR/revoked-server.crt"
openssl verify -crl_check -CAfile "$HELPDESK_CA_DIR/ca.crt" \
  -CRLfile "$HELPDESK_CA_DIR/ca.crl" .local/tls/server.crt
```

Проверка старого сертификата завершается ошибкой `certificate revoked`,
проверка нового возвращает `OK`.
