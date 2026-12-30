// Copyright (c) 2026 qembian contributors. Licensed under the Eclipse Public License v1.0.
//
// pcmtest.exe: PCM play and record through the phone's MMF stream API (DevSound -> A3F -> the PCM16 hardware device),
// the guest test of the host bridge's `audio` service (src/adaptation/audiobridge, docs/hostbridge/audio.md).
//   pcmtest play MS [RATE [CH]]   MS ms of a 1 kHz sine at 1/4 full scale (CMdaAudioOutputStream), default 16000 Hz mono
//   pcmtest record MS [RATE]      Record mono (default 8 kHz) via CMdaAudioInputStream
//   pcmtest duplex MS [RATE]      Record and play concurrently, default 16 kHz
// Output on RDebug:
//   "PCMTEST: play done E bytes N ms T"            E = MaoscPlayComplete's error (KErrUnderflow -10 = played out)
//   "PCMTEST: record done E bytes N peak P zero Z" P = largest |sample|, Z = zero samples
//   "PCMTEST: timeout" when nothing ended within MS + 8 s (a hang); "PCMTEST: exit E"
// The host side checks the fake's WAV (exact frame count, rate) and the record data (its sine). Original work.
#include <e32base.h>
#include <e32debug.h>
#include <mdaaudiooutputstream.h>
#include <mdaaudioinputstream.h>
#include <mda/common/audio.h>

static TTime Started;

static TInt Ms()
	{
	TTime now;
	now.UniversalTime();
	return (TInt)(now.MicroSecondsFrom(Started).Int64() / 1000);
	}

static TInt RateCap(TInt aHz)
	{
	switch (aHz)
		{
		case 8000: return TMdaAudioDataSettings::ESampleRate8000Hz;
		case 11025: return TMdaAudioDataSettings::ESampleRate11025Hz;
		case 16000: return TMdaAudioDataSettings::ESampleRate16000Hz;
		case 22050: return TMdaAudioDataSettings::ESampleRate22050Hz;
		case 32000: return TMdaAudioDataSettings::ESampleRate32000Hz;
		case 44100: return TMdaAudioDataSettings::ESampleRate44100Hz;
		case 48000: return TMdaAudioDataSettings::ESampleRate48000Hz;
		default: return 0;
		}
	}

// sin(2 pi k / 16) * 8192 for k = 0..15: a 1 kHz sine at 16 kHz (resampled index at other rates)
static const TInt16 KSine16[16] = { 0, 3135, 5793, 7568, 8192, 7568, 5793, 3135, 0, -3135, -5793, -7568, -8192, -7568,
									-5793, -3135 };

class CTest : public CBase, public MMdaAudioOutputStreamCallback, public MMdaAudioInputStreamCallback
	{
public:
	TInt iErr;
	TBool iRecord;
	CTest* iPartner;
	TBool iFinished;
	TBool iInputStarted;
	TInt iMs, iHz, iCh;
	TInt iBytes;				// played: written; record: received
	TInt iWant;
	TInt iPeak, iZero, iCross, iPrevious;
	TInt iQueued;				// play buffers with the stream
	TInt iSample;				// next sample index (play)
	TInt iCalls;				// record callbacks (the first ones are logged)
	TBool iStopping;
	CMdaAudioOutputStream* iOut;
	CMdaAudioInputStream* iIn;
	HBufC8* iBuf[4];
	TPtr8* iPtr[4];
	TMdaAudioDataSettings iSettings;
	CPeriodic* iWatchdog;
	~CTest()
		{
		delete iOut;
		delete iIn;
		delete iWatchdog;
		for (TInt i = 0; i < 4; ++i)
			{
			delete iPtr[i];
			delete iBuf[i];
			}
		}
	void ConstructL()
		{
		for (TInt i = 0; i < 4; ++i)
			{
			iBuf[i] = HBufC8::NewL(4096);
			iPtr[i] = new (ELeave) TPtr8(iBuf[i]->Des());
			}
		iWatchdog = CPeriodic::NewL(CActive::EPriorityStandard);
		iWatchdog->Start((iMs + 8000) * 1000, (iMs + 8000) * 1000, TCallBack(Timeout, this));
		}
	static TInt Timeout(TAny* aSelf)
		{
		RDebug::Printf("PCMTEST: timeout");
		CTest* t = static_cast<CTest*>(aSelf);
		t->iErr = KErrTimedOut;
		t->iWatchdog->Cancel();
		CActiveScheduler::Stop();
		return 0;
		}
	void Done(TInt aErr)
		{
		iErr = aErr;
		iFinished = ETrue;
		iWatchdog->Cancel();
		if (!aErr && iPartner && !iPartner->iFinished) return;
		CActiveScheduler::Stop();
		}
	// ---- play
	void FillNext()
		{
		while (iBytes < iWant && iQueued < 3)
			{
			TPtr8& p = *iPtr[(iBytes / 4096) % 4];
			p.Zero();
			const TInt step = 16000;			// table index advances 16000/iHz per sample
			while (p.Length() + 2 * iCh <= p.MaxLength() && iBytes + p.Length() < iWant)
				{
				TInt16 s = KSine16[(TInt)(((TInt64)iSample * step / iHz) % 16)];
				for (TInt c = 0; c < iCh; ++c)
					p.Append(reinterpret_cast<const TUint8*>(&s), 2);
				++iSample;
				}
			iBytes += p.Length();
			++iQueued;
			TRAPD(e, iOut->WriteL(p));
			if (e)
				{
				RDebug::Printf("PCMTEST: WriteL left %d", e);
				Done(e);
				return;
				}
			}
		}
	void MaoscOpenComplete(TInt aError)
		{
		RDebug::Printf("PCMTEST: open %d", aError);
		if (aError) { Done(aError); return; }
		TRAPD(e, iOut->SetAudioPropertiesL(RateCap(iHz), iCh == 2 ? TMdaAudioDataSettings::EChannelsStereo :
										   TMdaAudioDataSettings::EChannelsMono));
		if (e) { RDebug::Printf("PCMTEST: SetAudioPropertiesL left %d", e); Done(e); return; }
		iOut->SetVolume(iOut->MaxVolume() / 2);
		Started.UniversalTime();
#ifdef X6_BOUNDED_PLAY
        // Let DevSound open the input while playing a silent lead-in.
        // The first copy callback returns this descriptor before FillNext
        // can use it. Only the following tone contributes to iBytes.
        if (iPartner && iHz == 16000 && iCh == 1)
            {
            TPtr8& lead = *iPtr[3];
            lead.FillZ(3840); // 120 ms of PCM16
            ++iQueued;
            TRAPD(start, iOut->WriteL(lead));
            if (start) { --iQueued; Done(start); }
            return;
            }
#endif
		FillNext();
		}
#ifdef X6_BOUNDED_PLAY
    TBool iTailQueued;
    // Some S60 stream implementations stay open after accepting the last
    // buffer. Explicitly end the finite probe. The host checks the actual
    // output waveform independently of the stream's return value.
    static TInt FinishPlay(TAny* aSelf)
        {
        CTest* t = static_cast<CTest*>(aSelf);
        t->iWatchdog->Cancel();
        t->iStopping = ETrue;
        t->iOut->Stop();
        RDebug::Printf("PCMTEST: explicit stop after %d bytes, ms %d", t->iBytes, Ms());
        t->Done(t->iErr);
        return 0;
        }
#endif
	void MaoscBufferCopied(TInt aError, const TDesC8& /*aBuffer*/)
		{
		--iQueued;
		if (iPartner && !iInputStarted && !aError)
			{
			iInputStarted = ETrue;
			iPartner->iIn->Open(&iPartner->iSettings);
			}
		if (aError && aError != KErrAbort)
			RDebug::Printf("PCMTEST: buffer copied %d", aError);
		if (!aError)
            {
            FillNext();
#ifdef X6_BOUNDED_PLAY
            if (iQueued==0 && iBytes==iWant)
                {
                // BufferCopied releases the client descriptor before MMF
                // has necessarily emitted its last hardware block. Feed
                // one silent drain buffer for both X6 stream modes. The
                // drain must never count as requested signal or capture.
                if (!iTailQueued && iHz == 16000 && iCh == 1)
                    {
                    iTailQueued = ETrue;
                    TPtr8& tail = *iPtr[0]; // no outstanding descriptors
                    const TInt drainBytes = (iHz / 10) * iCh * sizeof(TInt16);
                    tail.FillZ(drainBytes);
                    ++iQueued;
                    TRAPD(end, iOut->WriteL(tail));
                    if (end) { --iQueued; Done(end); return; }
                    RDebug::Printf("PCMTEST: drain %d silent bytes after %d PCM bytes",
                                   drainBytes, iBytes);
                    return;
                    }
                iWatchdog->Cancel();
                iWatchdog->Start((iMs+300)*1000,1000000,TCallBack(FinishPlay,this));
                }
#endif
            }
		}
	void MaoscPlayComplete(TInt aError)
		{
		RDebug::Printf("PCMTEST: play done %d bytes %d ms %d", aError, iBytes, Ms());
		#ifdef X6_BOUNDED_PLAY
        // Stop() can synchronously issue MaoscPlayComplete(KErrCancel).
        // FinishPlay owns the single scheduler stop for this case.
        if (iStopping)
            {
            if (aError!=KErrCancel && aError!=KErrUnderflow)
                iErr=aError;
            return;
            }
#endif
        Done(aError == KErrUnderflow ? KErrNone : aError);
		}
	// ---- record
	void ReadNext()
		{
		TPtr8& p = *iPtr[0];
		p.Zero();
		p.Set(const_cast<TUint8*>(iBuf[0]->Ptr()), 0, 640);		// 40 ms per read: the callbacks show progress
		TRAPD(e, iIn->ReadL(p));
		if (e) { RDebug::Printf("PCMTEST: ReadL left %d", e); Done(e); }
		}
	void MaiscOpenComplete(TInt aError)
		{
		RDebug::Printf("PCMTEST: record open %d", aError);
		if (aError) { Done(aError); return; }
		TRAPD(e, iIn->SetAudioPropertiesL(RateCap(iHz), TMdaAudioDataSettings::EChannelsMono));
		if (e) { Done(e); return; }
		Started.UniversalTime();
		ReadNext();
		}
	void MaiscBufferCopied(TInt aError, const TDesC8& aBuffer)
		{
		if (aError)
			{
			if (iStopping && aError == KErrAbort)
				return;				// our own Stop
			RDebug::Printf("PCMTEST: record buffer %d", aError);
			return;					// MaiscRecordComplete follows
			}
		if (iCalls++ < 2)
			RDebug::Printf("PCMTEST: record buffer %d bytes", aBuffer.Length());
		for (TInt i = 0; i + 1 < aBuffer.Length(); i += 2)
			{
			TInt s = (TInt16)(aBuffer[i] | (aBuffer[i + 1] << 8));
			if (s < 0) s = -s;
			if (s > iPeak) iPeak = s;
			if (!s) ++iZero;
			}
		for (TInt a=0; a+1<aBuffer.Length(); a+=2)
            {
            TInt v = (TInt16)(aBuffer[a] | (aBuffer[a+1]<<8));
            if (v>0 && iPrevious<=0) ++iCross;
            iPrevious = v;
            }
        iBytes += aBuffer.Length();
		if (iBytes >= iWant)
			{
			// Stop() completes the pending read with KErrAbort and calls no MaiscRecordComplete [V QEMU 2026-12-01]:
			// report here (the old code waited for that callback and timed out: a test bug, not a record failure)
			iStopping = ETrue;
			iIn->Stop();
            RDebug::Printf("PCMTEST: positive crossings %d",iCross);
			RDebug::Printf("PCMTEST: record done 0 bytes %d peak %d zero %d ms %d", iBytes, iPeak, iZero, Ms());
			Done(KErrNone);
			}
		else
			ReadNext();
		}
	void MaiscRecordComplete(TInt aError)
		{
		RDebug::Printf("PCMTEST: record done %d bytes %d peak %d zero %d ms %d", aError, iBytes, iPeak, iZero, Ms());
		Done(iBytes >= iWant ? KErrNone : (aError ? aError : KErrGeneral));
		}
	};

static TInt Arg(TLex& aLex, TInt aDefault)
	{
	TInt v;
	aLex.SkipSpace();
	return aLex.Val(v) == KErrNone ? v : aDefault;
	}

static TInt RunL()
	{
	TBuf<128> cmd;
	User::CommandLine(cmd);
	TLex lex(cmd);
	TPtrC mode = lex.NextToken();
	CTest* t = new (ELeave) CTest;
	CleanupStack::PushL(t);
	const TBool duplex = mode.CompareF(_L("duplex")) == 0;
	t->iRecord = duplex || mode.CompareF(_L("record")) == 0;
	if (!t->iRecord && mode.CompareF(_L("play")) != 0)
		{
		RDebug::Printf("PCMTEST: usage: pcmtest play MS [RATE [CH]] | record MS [RATE] | duplex MS [RATE]");
		User::Leave(KErrArgument);
		}
	t->iMs = Arg(lex, 1000);
	t->iHz = Arg(lex, t->iRecord && !duplex ? 8000 : 16000);
	t->iCh = t->iRecord ? 1 : Arg(lex, 1);
	if (!RateCap(t->iHz) || t->iCh < 1 || t->iCh > 2)
		User::Leave(KErrArgument);
	t->iWant = (TInt)((TInt64)t->iMs * t->iHz / 1000) * 2 * t->iCh;
	t->ConstructL();
	RDebug::Printf("PCMTEST: %s %d ms %d Hz %d ch (%d bytes)", t->iRecord ? "record" : "play", t->iMs, t->iHz, t->iCh,
				   t->iWant);
	if (t->iRecord)
		{
		t->iIn = CMdaAudioInputStream::NewL(*t);
		t->iSettings.iSampleRate = RateCap(t->iHz);
		t->iSettings.iChannels = TMdaAudioDataSettings::EChannelsMono;
		if (!duplex) t->iIn->Open(&t->iSettings);
		}
	else
		{
		t->iOut = CMdaAudioOutputStream::NewL(*t);
		t->iOut->Open(&t->iSettings);
		}
	CTest* play = NULL;
	if (duplex)
		{
		play = new (ELeave) CTest;
		CleanupStack::PushL(play);
		play->iPartner = t;
		t->iPartner = play;
		play->iMs = t->iMs;
		play->iHz = t->iHz;
		play->iCh = 1;
		play->iWant = t->iWant;
		play->ConstructL();
		play->iOut = CMdaAudioOutputStream::NewL(*play);
		play->iSettings.iSampleRate = RateCap(play->iHz);
		play->iSettings.iChannels = TMdaAudioDataSettings::EChannelsMono;
		play->iOut->Open(&play->iSettings);
		}
	CActiveScheduler::Start();
	TInt err = t->iErr;
	if (play)
		{
		if (!err) err = play->iErr;
		CleanupStack::PopAndDestroy(play);
		}
	CleanupStack::PopAndDestroy(t);
	return err;
	}

GLDEF_C TInt E32Main()
	{
	CTrapCleanup* tc = CTrapCleanup::New();
	CActiveScheduler* as = new CActiveScheduler;
	CActiveScheduler::Install(as);
	TInt err = KErrNone;
	TRAPD(leave, err = RunL());
	if (leave)
		err = leave;
	RDebug::Printf("PCMTEST: exit %d", err);
	delete as;
	delete tc;
	return err;
	}
