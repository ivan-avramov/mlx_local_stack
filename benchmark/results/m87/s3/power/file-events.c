#include <CoreServices/CoreServices.h>
#include <sys/stat.h>
#include <stdio.h>
int main(int c,char**v){ struct stat st; stat("/System/Volumes/Data",&st); double a=atof(v[1]),b=atof(v[2]),s=atof(v[3]); unsigned long long p=0;
 for(double t=a;t<=b;t+=s){ unsigned long long i=FSEventsGetLastEventIdForDeviceBeforeTime(st.st_dev,t); if(p) printf("%.0f %lld\n",t,(long long)(i-p)); p=i;} }
