# Put the website online

These steps put the website on one AWS server with HTTPS. They take about an hour, most of it waiting.

You need this project on your computer with the MovieLens files in `data/ml-latest-small` (see the [README](../README.md#run-it)), and an email address and bank card for AWS.

Each block says where to run it: **on your computer** (Ubuntu or WSL) or **on the server**. Replace the words in `CAPITALS`.

## What it costs

| | Price in Singapore |
|---|---|
| Server (m7i-flex.large) | about $0.12 an hour while it is on |
| Public IP address | $0.005 an hour while it is on |
| 30 GB disk | about $3 a month, also while the server is stopped |

That is about $94 a month if the server is always on. $200 of credit lasts about two months that way, or six months at about 8 hours a day. Check the prices in AWS before you start, because they can change.

The free plan ends after 6 months or when the credit is gone. AWS then suspends the account, and deletes it after 90 days unless you upgrade.

## 1. Make a web address

1. Open [duckdns.org](https://www.duckdns.org) and sign in.
2. Type a name, such as `my-movies`, and choose **add domain**. Your address is `my-movies.duckdns.org`.
3. Keep the page open. You need the name and the **token** at the top. The token is a password, so don't share it.

## 2. Create the server

1. Create an [AWS account](https://aws.amazon.com/free/) and choose the **free plan**. Turn on MFA for it.
2. At the top right, choose the region **Asia Pacific (Singapore)**.
3. Open **EC2** and choose **Launch instance**. Fill in:

| Setting | Value |
|---|---|
| Name | `video-recommender` |
| Image | Ubuntu Server 24.04 LTS, **64-bit (x86)** |
| Instance type | `m7i-flex.large`. It should say "Free tier eligible" |
| Key pair | **Create new key pair**, name `video-recommender`, type ED25519, format `.pem`. The file downloads once, so keep it |
| Network settings | See below |
| Storage | 30 GiB, gp3 |

4. Under **Network settings**, choose **Create security group** and tick these three:
   - **Allow SSH traffic from**: change "Anywhere" to **My IP**
   - **Allow HTTPS traffic from the internet**
   - **Allow HTTP traffic from the internet**

   Nothing else may be open. The database, Kafka, Redis and Spark are then private twice: AWS blocks their ports, and Docker does not open them.
5. Choose **Launch instance**. Open the instance and copy its **Public IPv4 address**.

## 3. Connect to the server

**On your computer.** On WSL, the downloaded key is in `/mnt/c/Users/YOUR_WINDOWS_NAME/Downloads`.

```bash
mkdir -p ~/.ssh
cp /mnt/c/Users/YOUR_WINDOWS_NAME/Downloads/video-recommender.pem ~/.ssh/
chmod 600 ~/.ssh/video-recommender.pem
ssh -i ~/.ssh/video-recommender.pem ubuntu@SERVER_IP
```

Type `yes` the first time. The prompt changes to `ubuntu@ip-...`, which means that you are on the server.

**It hangs?** Your own IP address has probably changed. In EC2, open the instance, then **Security**, the security group, **Edit inbound rules**, and choose **My IP** again for SSH.

## 4. Prepare the server

**On the server:**

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y docker.io docker-compose-v2 docker-buildx git
sudo usermod -aG docker ubuntu
```

Add 4 GB of swap. It is only for safety, if the memory is ever full:

```bash
sudo fallocate -l 4G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-swap.conf
sudo reboot
```

This disconnects you. Wait a minute, connect again as in step 3, and check:

```bash
free -h
docker ps
```

`free` shows about 7.6 GB of memory and 4 GB of swap, and `docker ps` shows an empty table without an error.

## 5. Get the project and the data

**On the server:**

```bash
git clone https://github.com/saunghp/Big-data-video-recommendation-system.git app
cd app
mkdir -p data backups
```

The MovieLens files are not in Git, so copy them from your computer. **On your computer**, in the project folder:

```bash
scp -i ~/.ssh/video-recommender.pem -r data/ml-latest-small ubuntu@SERVER_IP:app/data/
```

## 6. Fill in the passwords

**On the server**, in the `app` folder. This makes the settings file with a random database password:

```bash
cp .env.example .env
chmod 600 .env
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" .env
nano .env
```

In `nano`, fill in:

- `DUCKDNS_NAME`: only the name, such as `my-movies`
- `DUCKDNS_TOKEN`: the token from step 1
- `TMDB_API_KEY`: leave it empty, or add your key

Press Ctrl+O and Enter to save, and Ctrl+X to close. Never copy this file into Git or a chat.

**About TMDB.** Its [terms](https://www.themoviedb.org/api-terms-of-use) say that its data may not be used "in connection with" a machine learning application. This website only shows TMDB's photos and texts and never trains on them, but its recommendations do use machine learning. Ask TMDB for permission before you add the key. Without it, the website draws its own artwork.

## 7. Start the website

**On the server**, in the `app` folder. Build the programs, which takes about 5 minutes:

```bash
docker compose build
```

Train the first model, which takes a few minutes. It ends with "Published the new model":

```bash
docker compose run --rm retrain python retrain.py --memory 1g
```

Start everything:

```bash
docker compose up -d
docker compose ps
```

Every line should say "Up". Within a minute or two, `https://MY-NAME.duckdns.org` opens in your browser.

## 8. Check it

1. The address starts with `https://` and the browser shows no warning.
2. Like a movie. The list changes within a few seconds.
3. The bottom of the page says what is saved.
4. **On your computer**, check that only the website is open to everyone:

```bash
for port in 80 443 3000 4040 5432 6379 8000 9092; do
  timeout 3 bash -c "</dev/tcp/MY-NAME.duckdns.org/$port" 2>/dev/null && echo "$port open" || echo "$port closed"
done
```

Only 80 and 443 should be open.

## Everyday use

Connect to the server and run `cd app` first.

| To do | Command |
|---|---|
| See if everything runs | `docker compose ps` |
| See messages and errors | `docker compose logs --tail 50` |
| See one program's messages | `docker compose logs --tail 50 stream` |
| See the memory of each program | `docker stats --no-stream` |
| Restart everything | `docker compose restart` |
| Retrain now | `docker compose exec retrain python retrain.py --memory 1g` |
| Use changes in `.env` | `docker compose up -d` |

Programs that crash start again by themselves, and so does everything when the server starts.

**The daily retrain** runs at 4:00 in the morning, Singapore time. If the server is off then, that day is skipped. If you always stop the server at night, it never retrains by itself, so run "Retrain now" once in a while. Likes still change a visitor's list at once without it.

## Update the website

Push your changes to GitHub first. Then, **on the server**:

```bash
cd ~/app
git pull
docker compose build
docker compose up -d
docker image prune -f
```

The website is away for a few seconds. If you changed the model settings, also run "Retrain now".

About once a month, install Ubuntu's updates and newer versions of Caddy, PostgreSQL and Redis:

```bash
sudo apt update && sudo apt upgrade -y
docker compose pull caddy db redis backup
docker compose up -d
sudo reboot
```

## Backups

Once a day, the server saves the guests, their likes and their hidden movies in `app/backups`, and keeps each file for 7 days. Everything else can be made again.

These files are on the same disk, so also copy them to your computer sometimes. **On your computer**, in the project folder:

```bash
mkdir -p backups
scp -i ~/.ssh/video-recommender.pem "ubuntu@SERVER_IP:app/backups/*.gz" backups/
```

Visitors are told that backups are deleted within 7 days, so delete your copies after 7 days too.

To put a backup back, run this **on the server**. It replaces the guests and likes that are there now, and takes a few minutes:

```bash
ls backups
bash deploy/restore.sh backups/guests-YEAR-MONTH-DAY.sql.gz
```

## Stop the server to save credit

In EC2, select the instance and choose **Instance state**, then **Stop instance**. The website is offline, your data stays, and you only pay for the disk.

To start it again, choose **Start instance**. The server gets a new IP address, and tells DuckDNS about it by itself. The website is back after 2 to 5 minutes. For SSH and `scp`, use the new address from EC2, or `MY-NAME.duckdns.org`.

Look at your remaining credit under **Billing and Cost Management**, then **Credits**.

## Delete everything

This deletes the website and all guest data. It can't be undone.

1. In EC2, select the instance and choose **Instance state**, then **Terminate (delete) instance**.
2. Open **Volumes**. If the 30 GB disk is still there after a few minutes, delete it.
3. Check that **Snapshots** and **Elastic IPs** are empty.
4. Delete the `video-recommender` security group and key pair.
5. On duckdns.org, delete your domain.
6. **On your computer:** `rm ~/.ssh/video-recommender.pem` and delete your copies in `backups`.
7. Look at the bill the next day. It should not grow anymore. You can also close the AWS account under **Account**.

To delete only the website's data and keep the server, run this in the `app` folder: `docker compose down -v` and `rm -f backups/*.gz`.

## If something goes wrong

| Problem | What to do |
|---|---|
| The address does not open | `docker compose logs duckdns` must say that the address points to this server. If not, check the name and token in `.env` |
| The browser warns about the certificate | `docker compose logs caddy`. Ports 80 and 443 must be open in the security group. Caddy tries again by itself |
| "The movies can't be loaded right now" | `docker compose logs api`. If you have not trained a model yet, do the training in step 7 |
| Likes don't change the list | `docker compose logs stream`, then `docker compose restart stream` |
| "Set ... in .env" | That line in `.env` is empty |
| "bind source path does not exist" | The MovieLens files are missing. Repeat the copy in step 5 |
| "Too many requests" | A visitor may start 10 new guests an hour and make 600 requests a minute. `docker compose restart api` starts the count again |
| The disk is full (`df -h`) | `docker system prune -f` |
