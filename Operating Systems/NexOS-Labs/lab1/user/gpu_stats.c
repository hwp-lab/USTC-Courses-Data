#include "user.h"
#include "fcntl.h"
#include "gpu.h"

int main(int argc, char *argv[]){
    int fd;
    struct gpu_stats st;
 
    fd=open("/gpu",O_RDWR);
    if(fd<0){
        printf("gpu_stats: cannot open /gpu\n");
        exit(1);
    }    

    if(ioctl(fd,GPU_IOC_GET_STATS,(uint64)&st)<0){
        printf("gpu_stats: ioctl failed\n");
        close(fd);
        exit(1);
    }

    printf("gpu matmul_ops: %llu\n",st.matmul_ops);

    close(fd);
    exit(0);
}