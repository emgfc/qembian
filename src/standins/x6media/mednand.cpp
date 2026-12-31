// SPDX-License-Identifier: EPL-1.0
// X6 system volume. Syborg presents sectors after translation, so there
// are no raw OneNAND pages, erase operations or bad-block tables.
#include <kernel/kernel.h>
#include "syborg.h"
#define NVMEM_PDDNAME "Media.Nand"
#define NVMEM_MEDIADEVICE EFixedMedia1
#define NVMEM_DRIVECOUNT 1
#define NVMEM_DRIVELIST 1
#define NVMEM_NUMMEDIA 1
#define NVMEM_DRIVENAME "Nand"
#define NVMEM_DRIVEATT (KDriveAttLocal | KDriveAttInternal)
#include "syborg_mednvmemory.cpp"
