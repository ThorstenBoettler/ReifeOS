# Backup

An SD card does not last forever. A backup saves measurements, settings, programs, users and
access data to a network share, for example on a NAS. The cabinet keeps running meanwhile.

Pictures of timelapses are not in the backup. Save what you want to keep of them as a video.

## Setting up

<img src="../bilder/backup.webp" alt="The settings for the backup" width="620">

1. **Choose the kind of share.** SMB is the normal share of Windows and most NAS, with user and
   password. NFS knows no password, there the NAS allows the address of the Pi.
2. Enter the **share**:
   - SMB: `//nas.local/backup`
   - NFS: `nas.local:/volume1/backup`
3. For SMB, **user and password** of a user on the NAS who may write there.
4. Switch on **Back up automatically**, for example every 7 days at 03:00.
5. **Save.** ReifeOS tries the connection right away and says whether it works.
6. Do one **Back up now** and have a look on the NAS.

“Automatic ones to keep” says how many automatic backups stay, the Pi deletes older ones. Those
made by hand always stay.

The backup also holds the access data for email and the other channels. So the share should not
be readable for everyone in the network.

To notice when a backup does not work, tick “Backup failed” under
[Notifications](benachrichtigungen.md).

## Restoring

After replacing the card, or when something has gone thoroughly wrong:

1. On a new card, first [install ReifeOS](installation.md) and set a password. It is only valid
   until the backup is restored.
2. Under “System” > “Restore a backup”, **Choose from the NAS** or **Choose a file**. For the
   NAS the share has to be set up above.
3. ReifeOS checks the backup and shows what is in it. Up to here nothing changes.

   <img src="../bilder/backup-einspielen.webp" alt="A checked backup before restoring" width="620">

4. **Restore this backup** and confirm. ReifeOS stops for one to two minutes for this.
5. Log in again, with the user and password **from the backup**.

Everything that has been added since the backup is gone then. If ReifeOS does not start with the
backup, it goes back to the state from before by itself.

If the backup has other components than the Pi, ReifeOS asks whether to take them over too. If
this Pi is a replacement for the same cabinet: yes.

ReifeOS does not accept a backup from a newer version. In that case do an [update](updates.md)
first.

### Going back after all

The state from before the restore stays on the Pi until the next restore. You can get it back
over SSH:

```sh
sudo systemctl stop reifeos
sudo -u reifeos reifeos restore undo
sudo systemctl start reifeos
```
