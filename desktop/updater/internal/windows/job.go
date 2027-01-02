//go:build windows

package windows

import (
	"syscall"
	"unsafe"
)

var (
	kernel              = System("kernel32.dll")
	createJobObject     = kernel.NewProc("CreateJobObjectW")
	setInformationJob   = kernel.NewProc("SetInformationJobObject")
	assignProcessToJob  = kernel.NewProc("AssignProcessToJobObject")
	getDiskFreeSpace    = kernel.NewProc("GetDiskFreeSpaceExW")
	getCommandLine      = kernel.NewProc("GetCommandLineW")
	processAllowedInJob = uint32(0x0100 | 0x0001) // PROCESS_SET_QUOTA | PROCESS_TERMINATE
)

// Job ends all its processes when it is closed, also if this program is ended.
type Job syscall.Handle

// NewJob makes an empty one.
func NewJob() (Job, error) {
	handle, _, err := createJobObject.Call(0, 0)
	if handle == 0 {
		return 0, err
	}
	// JOBOBJECT_EXTENDED_LIMIT_INFORMATION
	var limits struct {
		ProcessTime, JobTime   int64
		Flags                  uint32
		MinimumSet, MaximumSet uintptr
		ActiveProcesses        uint32
		Affinity               uintptr
		Priority, Scheduling   uint32
		Transfers              [6]uint64
		Memory                 [4]uintptr
	}
	limits.Flags = 0x2000 // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
	if ok, _, err := setInformationJob.Call(handle, 9, uintptr(unsafe.Pointer(&limits)), unsafe.Sizeof(limits)); ok == 0 {
		syscall.CloseHandle(syscall.Handle(handle))
		return 0, err
	}
	return Job(handle), nil
}

// Add puts a process, and everything it starts from now on, into the job.
func (j Job) Add(process int) error {
	handle, err := syscall.OpenProcess(processAllowedInJob, false, uint32(process))
	if err != nil {
		return err
	}
	defer syscall.CloseHandle(handle)
	if ok, _, err := assignProcessToJob.Call(uintptr(j), uintptr(handle)); ok == 0 {
		return err
	}
	return nil
}

// Close ends all processes of the job.
func (j Job) Close() error { return syscall.CloseHandle(syscall.Handle(j)) }

// FreeSpace is what the user may still write to the disk of a folder.
func FreeSpace(folder string) (int64, error) {
	var free int64
	if ok, _, err := getDiskFreeSpace.Call(uintptr(unsafe.Pointer(text(folder))), uintptr(unsafe.Pointer(&free)), 0, 0); ok == 0 {
		return 0, err
	}
	return free, nil
}

// CommandLine is how this program was started, exactly as it was written.
func CommandLine() string {
	pointer, _, _ := getCommandLine.Call()
	return stringAt(pointer)
}
