#!/bin/bash
# Start MariaDB (needed by slurmdbd), then run the command as the slurm user.
#
# slurm has ID 1000 here and in each run's users.sim, and Slurm's daemons need the two to
# agree. RUN_DIR, a folder of the host's, belongs to whoever prepared it. If that is another
# ID, slurm owns RUN_DIR while the command runs and the folder goes back to its owner
# afterwards. (Giving slurm the host user's ID instead could collide with the simulated users,
# who have IDs from 2001.)
set -e

mkdir -p /run/mysqld && chown mysql:mysql /run/mysqld
(mysqld_safe --user=mysql >/var/log/mysqld_safe.log 2>&1 &)
for i in $(seq 1 60); do
    mysqladmin ping --silent 2>/dev/null && break
    sleep 1
done
mysqladmin ping --silent || { echo "MariaDB did not start" >&2; exit 1; }

as_slurm=(sudo -E -u slurm PATH="$PATH" PYTHONPATH="$PYTHONPATH" HOME=/home/slurm)

[ -n "${RUN_DIR:-}" ] || exec "${as_slurm[@]}" "$@"

owner="$(stat -c %u:%g "$RUN_DIR")"
if [ "${owner%:*}" != "$(id -u slurm)" ]; then
    trap 'chown -R "$owner" "$RUN_DIR"' EXIT
    chown -R slurm:slurm "$RUN_DIR"
fi
sudo -u slurm test -r "$RUN_DIR/etc/slurm.conf" -a -r /work/controller/tick.py || {
    echo "The container's slurm user cannot read the project folder or $RUN_DIR." >&2
    echo "Open the folder on the host: chmod a+rx . && chmod -R a+rX sim controller config results" >&2
    exit 1
}
"${as_slurm[@]}" "$@"
