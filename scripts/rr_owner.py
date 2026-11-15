#!/usr/bin/env python3
"""Official project Owner CLI; never exposes an Agent HTTP endpoint."""
import argparse
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from workbench.rr_review.core import Store, check, canonical, loads, plain_file, digest, Refused

ROOT = Path(__file__).resolve().parents[1]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--state', type=Path, default=ROOT/'.local/rr-light-novel')
    commands = parser.add_subparsers(dest='command',required=True)
    pending = commands.add_parser('pending'); pending.add_argument('--after',default=''); pending.add_argument('--limit',type=int,default=20)
    read = commands.add_parser('read'); read.add_argument('id'); read.add_argument('--output',type=Path,required=True)
    ack = commands.add_parser('ack'); ack.add_argument('id'); ack.add_argument('--read-file',type=Path,required=True)
    result = commands.add_parser('result'); result.add_argument('id'); result.add_argument('--revision',type=int,required=True); result.add_argument('--description',required=True)
    args = parser.parse_args()
    check(os.getuid() == 1000,403,'owner_required')
    # Default state must already exist; CLI never initializes another business store.
    check(args.state.is_dir(),503,'store_not_started')
    store = Store(args.state)
    if args.command == 'pending':
        value = store.pending(args.limit,args.after)
    elif args.command == 'read':
        value = store.read(args.id)
        fd = os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        try:
            with os.fdopen(fd,'wb') as out:
                out.write(canonical(value)); out.flush(); os.fsync(out.fileno())
        except BaseException:
            raise
        value = {'feedback_id':args.id,'revision':value['revision'],'read_file':str(args.output),'read_sha256':digest(canonical(value))}
    elif args.command == 'ack':
        value = loads(plain_file(args.read_file,3*1024*1024))
        current = store.read(args.id)
        check(value['feedback_id'] == args.id and value['payload'] == current['payload']
              and value['revision'] == current['revision'] and value['attachment_bytes'] == current['attachment_bytes']
              and value['payload_sha256'] == current['payload_sha256'],409,'read_receipt_conflict')
        value = store.ack(args.id,{key:current[key] for key in ('revision','payload_sha256','attachments')})
    else:
        value = store.result(args.id,args.revision,args.description)
    print(canonical(value).decode())

if __name__ == '__main__':
    try:
        main()
    except (Refused,OSError,ValueError,KeyError) as error:
        print(canonical({'error':error.code if isinstance(error,Refused) else 'owner_operation_failed'}).decode(),file=sys.stderr)
        sys.exit(1)
