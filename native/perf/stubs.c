/* Names of Android's own libraries, only to link against; the phone has the real ones. */
#define F(name) void name(void) {}
F(syscall) F(sigaction) F(dladdr) F(snprintf) F(strrchr) F(strstr) F(open) F(read) F(close) F(__android_log_write)
