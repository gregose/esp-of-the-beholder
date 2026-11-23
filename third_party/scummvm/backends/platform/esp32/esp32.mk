# Picked up by ScummVM's make system to archive enabled detection objects.
libs: $(DETECT_OBJS) $(OBJS)
	$(AR)P libdetect.a $(DETECT_OBJS)
	$(RANLIB) libdetect.a
