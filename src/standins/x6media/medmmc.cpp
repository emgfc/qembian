// SPDX-License-Identifier: EPL-1.0
// The 16 GiB volume is soldered mass storage, unlike the N95 card slot.
// Syborg's second flash window provides the sector interface and IRQ.
#include <kernel/kernel.h>
#include "syborg.h"
#define NVMEM_HWBASE KHwSVPNandDevice
#define NVMEM_IRQ 14
#define NVMEM_PDDNAME "Media.MmcF"
#define NVMEM_MEDIADEVICE EFixedMedia3
#define NVMEM_DRIVECOUNT 1
#define NVMEM_DRIVELIST 2
#define NVMEM_NUMMEDIA 1
#define NVMEM_DRIVENAME "MEDMMC"
#define NVMEM_DRIVEATT (KDriveAttLocal | KDriveAttInternal)
#include "syborg_mednvmemory.cpp"
