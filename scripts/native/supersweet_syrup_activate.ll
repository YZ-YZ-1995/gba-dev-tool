
define i32 @activate(i32 %holder,i32 %script) nounwind {
entry:
 %valid=icmp ult i32 %holder,4
 br i1 %valid,label %alive,label %no
alive:
 %living=call i32 inttoptr(i32 164999333 to i32(i32)*)(i32 %holder)
 %ok=icmp ne i32 %living,0
 br i1 %ok,label %slot,label %no
slot:
 %slotdelta=shl i32 %holder,1
 %slotaddr=add i32 %slotdelta,33701998
 %slotp=inttoptr i32 %slotaddr to i16*
 %slot16=load volatile i16,i16* %slotp,align 2
 %party=zext i16 %slot16 to i32
 %party_ok=icmp ult i32 %party,6
 br i1 %party_ok,label %state,label %no
state:
 %side0=call i32 inttoptr(i32 164856003 to i32(i32)*)(i32 %holder)
 %side=and i32 %side0,1
 %sidebits=mul i32 %side,6
 %index=add i32 %sidebits,%party
 %bit=shl i32 1,%index
 %battle=load volatile i32,i32* inttoptr(i32 33702424 to i32*),align 4
 %stateaddr=add i32 %battle,300
 %statep=inttoptr i32 %stateaddr to i16*
 %state16=load volatile i16,i16* %statep,align 2
 %used=zext i16 %state16 to i32
 %already=and i32 %used,%bit
 %fresh=icmp eq i32 %already,0
 br i1 %fresh,label %count,label %no
count:
 %count8=load volatile i8,i8* inttoptr(i32 33701996 to i8*),align 1
 %n=zext i8 %count8 to i32
 %validcount=icmp ule i32 %n,4
 br i1 %validcount,label %loop,label %no
loop:
 %i=phi i32 [0,%count],[%next,%advance]
 %inside=icmp ult i32 %i,%n
 %safe=icmp ult i32 %i,4
 %both=and i1 %inside,%safe
 br i1 %both,label %check_side,label %no
check_side:
 %other0=call i32 inttoptr(i32 164856003 to i32(i32)*)(i32 %i)
 %other=and i32 %other0,1
 %enemy=icmp ne i32 %other,%side
 br i1 %enemy,label %check_alive,label %advance
check_alive:
 %target_alive=call i32 inttoptr(i32 164999333 to i32(i32)*)(i32 %i)
 %target_ok=icmp ne i32 %target_alive,0
 br i1 %target_ok,label %apply,label %advance
advance:
 %next=add i32 %i,1
 br label %loop
apply:
 %marked=or i32 %used,%bit
 %marked16=trunc i32 %marked to i16
 store volatile i16 %marked16,i16* %statep,align 2
 %owner8=trunc i32 %holder to i8
 %target8=trunc i32 %i to i8
 store volatile i8 %owner8,i8* inttoptr(i32 33702411 to i8*),align 1
 store volatile i8 %target8,i8* inttoptr(i32 33702412 to i8*),align 1
 store volatile i8 %owner8,i8* inttoptr(i32 33703051 to i8*),align 1
 %resources=load volatile i32,i32* inttoptr(i32 33703068 to i32*),align 4
 %owneraddr=add i32 %resources,216
 %ownerptr=inttoptr i32 %owneraddr to i8*
 store volatile i8 %owner8,i8* %ownerptr,align 1
 call void inttoptr(i32 164933749 to void(i32)*)(i32 %script)
 ret i32 1
no:
 ret i32 0
}
