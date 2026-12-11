__VK__ = '0000000000-000000000000-000000000000'
try:
    import winreg
except:
    pass
import os, subprocess, re, sys, traceback
import numpy as np
from qgis.PyQt.QtCore import QObject, pyqtSignal, QVariant, QMetaType
from qgis.PyQt.QtWidgets import QMessageBox
from qgis.core import QgsVectorFileWriter, QgsFields, QgsField, QgsWkbTypes, QgsFeature, NULL
from ..tuflowqgis_library import convertFormattedTimeToTime
import hashlib

try:
    from PyQt6.QtCore import Qt
    is_qt6 = True
except ImportError:
    is_qt6 = False

if is_qt6:
    QT_STRING = QMetaType.Type.QString
    QT_INT = QMetaType.Type.Int
    QT_LONG = QMetaType.Type.Long
    QT_LONG_LONG = QMetaType.Type.LongLong
    QT_FLOAT = QMetaType.Type.Float
    QT_DOUBLE = QMetaType.Type.Double
else:
    try:
        QT_STRING = QMetaType.QString
        QT_INT = QMetaType.Int
        QT_LONG = QMetaType.Long
        QT_LONG_LONG = QMetaType.LongLong
        QT_FLOAT = QMetaType.Float
        QT_DOUBLE = QMetaType.Double
    except:
        QT_STRING = QVariant.String
        QT_INT = QVariant.Int
        QT_LONG = QVariant.Long
        QT_LONG_LONG = QVariant.LongLong
        QT_FLOAT = QVariant.Float
        QT_DOUBLE = QVariant.Double

# try:
    # from .checksum import checkSum
# except ImportError:
    # pass


def getCheckSum(descriptor, vk=None):

    if vk != __VK__:
        return None

    with open(descriptor, "rb") as f:
        bytes = f.read()  # read file as bytes
        readable_hash = hashlib.md5(bytes).hexdigest()  # nosec B324
        # Combine MD5 Hash for input XML file with vendor key
        combined = readable_hash + __VK__

    # Python Script to find MD5 hash value for the combined string, this is what is used in the input file for ReFH2
    return hashlib.md5(combined.encode('utf-8')).hexdigest()  # nosec B324


def refh2Version(exe, vk=None):
    """Returns refh2 version."""

    if vk != __VK__:
        return None

    args = [exe, '--version']
    CREATE_NO_WINDOW = 0x08000000
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,  # nosec B603
                            creationflags=CREATE_NO_WINDOW)
    try:
        proc.wait(timeout=5)
        out, err = proc.communicate()
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return None
    return out.decode('utf-8').strip()


def isBFIHOST19Descriptor(descriptor, vk=None) -> bool:
    """

    :param descriptor: str
    :return: bool
    """

    if vk != __VK__:
        return None

    isBFIHOST19Descriptor = False

    try:
        text = ''.join(open(descriptor, "r").readlines())
        if re.findall(r"<bfihost19.*>", text, flags=re.IGNORECASE):
            isBFIHOST19Descriptor = True
    except:
        pass

    return isBFIHOST19Descriptor


class Refh2(QObject):
    """Class for obtaining ReFH2 data and
    processing into TUFLOW
    
    Inherits from QObject so signals and QThread can be used.
    """
    
    England = 'ENGWANI'
    Scotland = 'SCOTLAND'
    Winter = 'WINTER'
    Summer = 'SUMMER'
    Urban = 'URBANISED'
    Rural = 'RURAL'
    GrossRainfall = 1
    UrbanRainfall = 2
    RuralRainfall = 3
    NetRainfall = 5
    DirectRunoff = 6
    BaseFlow = 7
    TotalRunoff = 8
    UserArea = 10
    QgisArea = 11
    RF = 12
    SA = 13
    SA_RF = 14
    BC_2d = 15
    BC_1d = 16
    AutoPad = 20
    NoPad = 21
    UserPad = 22
    
    # signals
    locatingExe = pyqtSignal()
    checkingVersion = pyqtSignal()
    compilingArgs = pyqtSignal()
    refh2Start = pyqtSignal()
    tuflowProcessingStart = pyqtSignal()
    finished = pyqtSignal(str)
    
    def __init__(self, inputs: dict=None, vk=None) -> None:
        QObject.__init__(self)
        if vk != __VK__:
            self.finished.emit("Could not calculate checksum.")
            return
        self.inputs = inputs
        self.data = None
        self.headers = []
        self.bcdbaseContent = []

    def run(self, *args, **kwargs) -> None:
        """
        Run the tool using ReFH2 cmd API
        
        :return: None
        """

        if 'exe' not in self.inputs:
            exeLoc = self.findExe()
            if 'error' in exeLoc.lower():
                self.finished.emit(exeLoc)
                return
            else:
                self.inputs['exe'] = exeLoc

        # version check
        self.checkingVersion.emit()
        exe = self.inputs['exe']
        refv = refh2Version(exe, __VK__)
        if refv is None:
            self.finished.emit("Could not determine ReFH2 version. "
                               f"Most likely caused by executing the following exe:\n{exe}\n\nMaybe check firewall "
                               f"or try re-installing ReFH2")
            return
        refv_list = refv.split('.')
        refv_float = float('{0}.{1}'.format(*refv_list[:2]))
        
        # arguments
        self.compilingArgs.emit()
        try:
            infile = '--infile={0}'.format(self.inputs['descriptor'])
            #outfile = '--outfile={0}'.format(self.inputs['output file'])
            #checksum = '--checksum={0}'.format(checkSum(self.inputs['descriptor']))
            cs = getCheckSum(self.inputs['descriptor'], __VK__)
            if cs is None:
                self.finished.emit("Could not calculate checksum.")
                return
            checksum = '--checksum={0}'.format(cs)
            vendor = '--vendor=bmt'
            mode = '--mode=HYDROGRAPH'
            returnperiods = '--returnperiods={0}'.format(','.join([str(x) for x in self.inputs['return periods']]))
            country = '--country={0}'.format(self.inputs['location'])
            #model = '--model={0}'.format(self.inputs['output hydrograph type'])
            seasonality = '--seasonality={0}'.format(self.inputs['season'])
            plotscale = '--plotscale=NO'
            area = '--area={0}'.format(self.inputs['area'])
            urbanArea = '--urbanarea={0}'.format(self.inputs['urban area'])
            reportoutputfolder = '--reportoutputfolder={0}'.format(os.path.dirname(self.inputs['output file']))
            rainModel = '--rainmodel={0}'.format(self.inputs['rain model'])
            engine = '--engine={0}'.format(self.inputs['engine version'])
            arf = '--arf={0}'.format(self.inputs['arf']) if self.inputs['arf'] is not None else None


            isBFIHOST19 = isBFIHOST19Descriptor(self.inputs['descriptor'], __VK__)
            if isBFIHOST19 is None:
                self.finished.emit("Could not calculate checksum.")
                return
            msg = None
            if refv_float < 3.0 and isBFIHOST19:
                msg = f"Installed ReFH2 version ({refv}) does not support BFIHOST19 Descriptors\n" \
                      f"Please download and install the latest from the WHS Website."
                self.finished.emit(msg)
                return
            if refv_float < 3.2 and self.inputs['engine version'] > 2.2:
                msg = f"Installed ReFH2 version ({refv}) does not support engine version 2.3\n" \
                      f"Please download and install the latest from the WHS Website or choose engine version 2.2."
                self.finished.emit(msg)
                return

            durations = self.inputs['durations']
            timesteps = self.inputs['timesteps']
            if not durations:
                self.inputs['durations'] = [None]
                durations = [None]  # dummy entry
        except Exception as e:
            self.finished.emit(f"Error compiling arguments: {e}")
            return

        try:
            index = -1
            for j, dur in enumerate(durations):
                for i, (k, m) in enumerate(self.inputs['output hydrograph type'].items()):
                    index += 1
                    model = f'--model={m}'
                    outfile = '--outfile={0}_{1}.csv'.format(self.inputs['output file'], m)
                    self.inputs['output file final'] = outfile[10:]
                    args = [exe, infile, outfile, checksum, vendor, mode, returnperiods,
                            country, model, seasonality, plotscale, area, reportoutputfolder,
                            rainModel, engine, urbanArea]

                    if dur is not None:
                        outfile = '--outfile={0}_{1}_{2}.csv'.format(self.inputs['output file'], m, dur.replace(':', '-'))
                        self.inputs['output file final'] = outfile[10:]
                        args[2] = outfile
                        duration = '--duration={0}'.format(dur)
                        timestep = '--timestep={0}'.format(timesteps[j])
                        args.append(duration)
                        args.append(timestep)

                    if self.inputs['engine version'] > 2.2:
                        if arf is not None:
                            args.append(arf)

                    self.refh2Start.emit()
                    CREATE_NO_WINDOW = 0x08000000
                    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,  # nosec B603
                                            creationflags=CREATE_NO_WINDOW)
                    proc.wait()
                    out, err = proc.communicate()
                    if out:
                        msg = out.decode('utf-8')

                    if out:
                        if re.findall(r"^\d*:", msg):
                            try:
                                code = int(re.findall(r"^\d*:", msg)[0][:-1])
                                if code == 6040:
                                    self.processIntoTuflow(msg=f"WARNING {msg}", model=k, model_type=m, index=index, iter=i, iDur=j)
                                    continue
                            except ValueError:
                                self.finished.emit(msg)
                                return
                        self.finished.emit(msg)
                        return
                    else:
                        self.processIntoTuflow(model=k, model_type=m, index=index, iter=i, iDur=j)
        except Exception as e:
            self.finished.emit(f'Error occurred running ReFH2 process: {e}')
            return
        
    def processIntoTuflow(self, msg='', model=None, index=0, model_type=None, iter=0, iDur=0) -> None:
        """
        Processing the output data from ReFH2
        into TUFLOW format.
        
        :return: None
        """

        self.tuflowProcessingStart.emit()

        # mIter = len(set([x for k, x in self.inputs['output hydrograph type'].items()]))
        mIter = len([x for k, x in self.inputs['output hydrograph type'].items()])
        mDur = len(self.inputs['durations'])

        if self.inputs['do output rainfall'] or self.inputs['do output hydrograph']:
            # manipulate output data
            self.convertFormatToTuflow(model, iter, mIter, model_type, index, mIter * mDur, iDur)
            
            # create TEF
            if index == 0:
                self.createTEF()
            
            # create bc_dbase
            if index < mIter:
                self.createBcDbase(model, iter, mIter, model_type)
            
            # create GIS
            if index == 0:
                self.createGis()
            
        if index + 1 == mIter * mDur:
            self.finished.emit(msg)

    def getTimestep(self, model=None) -> float:
        """
        Works out what the timestep is from the REFH2 output file

        :return: float
        """

        timeFirst = None
        timeSecond = None
        timestep = 0
        f = self.inputs['output file final']
        #f = "{0}_{1}.csv".format(self.inputs['output file'], self.inputs['output hydrograph type'][model])
        try:
            with open(f, 'r') as fo:
                for i, line in enumerate(fo):
                    comp = line.split(',')
                    if i > 0:
                        if timeFirst is not None and timeSecond is None:
                            timeSecond = convertFormattedTimeToTime(comp[0])
                            timestep = timeSecond - timeFirst
                            break
                        if timeFirst is None:
                            timeFirst = convertFormattedTimeToTime(comp[0])
        except IOError:
            self.finished.emit('Error Opening {0}'.format(f))
            return 0
        except Exception:
            self.finished.emit('Unexpected error calculating timestep from {0}'.format(self.inputs['output file']))
            return 0

        return timestep
        
    def convertFormatToTuflow(self, model=None, iter=0, mIter=1, model_type=None, index=0, mIndex=1, iDur=0) -> None:
        """
        Converts the native output from
        ReFH2 to TUFLOW compatible - change time column and remove unwanted columns
        
        :return: None
        """

        # name = '{0}_TUFLOW.csv'.format(os.path.basename(os.path.splitext(self.inputs['output file'])[0]))
        if self.inputs['durations'][0] is not None:
            #iDur = int((index - iter) / len(self.inputs['durations']))
            name = '{0}_{1}.csv'.format(os.path.basename(self.inputs['output file']), self.inputs['durations'][iDur].replace(":", "-"))
            self.inputs['source file'] = '{0}_~DUR~.csv'.format(os.path.basename(self.inputs['output file']))
        else:
            name = '{0}.csv'.format(os.path.basename(self.inputs['output file']))
            self.inputs['source file'] = name
        outfile = os.path.join(os.path.dirname(self.inputs['output file']), name)
        timehr = None
        contents = []
        timestep = self.getTimestep(model)
        if not timestep:
            return
        try:
            f = self.inputs['output file final']
            #f = "{0}_{1}.csv".format(self.inputs['output file'], self.inputs['output hydrograph type'][model])
            with open(f, 'r') as fo:
                for i, line in enumerate(fo):
                    lineComp = line.split(',')
                    if i == 0:
                        contents.append('Time (hr)')
                    else:
                        if i == 1:  # insert zero values
                            # first time
                            zeros = ['0'] * len(self.inputs['return periods']) * len(self.inputs['output data'])
                            contents[-1] = ('{0}0'.format(contents[-1]))
                            contents.append(','.join(zeros) + '\n')
                        timehr = convertFormattedTimeToTime(lineComp[0]) + timestep
                        contents[-1] = ('{0}{1:.2f}'.format(contents[-1], timehr))
                    for k in range(len(self.inputs['return periods'])):
                        for j, outdata in enumerate(self.inputs['output data']):
                            contents.append(lineComp[outdata + 8*k].strip())  # 8 columns in source file
                            if j + 1 == len(self.inputs['output data']) and k + 1 == len(self.inputs['return periods']):
                                contents[-1] = contents[-1] + '\n'
                            if i == 0 and k == 0:
                                sourceHeader = lineComp[outdata].strip()
                                sourceHeaderWoARI = re.split(r'[0-9]+ year', sourceHeader)
                                if len(sourceHeaderWoARI) == 2:
                                    sourceHeaderWildcard = '{0}~ARI~{1}'.format(sourceHeaderWoARI[0], sourceHeaderWoARI[1])
                                else:
                                    sourceHeaderWildcard = '!! ERROR occured getting header name !!'
                                if 'net rain' in sourceHeaderWildcard.lower():
                                    if model_type == self.inputs['output hydrograph type']["rainfall"]:
                                        self.inputs['net rainfall source column'] = sourceHeaderWildcard
                                elif 'design rain' in sourceHeaderWildcard.lower():
                                    if model_type == self.inputs['output hydrograph type']["rainfall"]:
                                        self.inputs['design rainfall source column'] = sourceHeaderWildcard
                                elif 'direct runoff' in sourceHeaderWildcard.lower():
                                    if model_type == self.inputs['output hydrograph type']["hydrograph"]:
                                        self.inputs['direct runoff inflow source column'] = sourceHeaderWildcard
                                elif 'baseflow' in sourceHeaderWildcard.lower():
                                    if model_type == self.inputs['output hydrograph type']["hydrograph"]:
                                        self.inputs['baseflow inflow source column'] = sourceHeaderWildcard
                                elif 'total flow' in sourceHeaderWildcard.lower():
                                    if model_type == self.inputs['output hydrograph type']["hydrograph"]:
                                        self.inputs['total inflow source column'] = sourceHeaderWildcard
                # write a zero entry at the end
                if timehr:
                    contents[-1] = ('{0}{1}'.format(contents[-1], timehr + timestep))
                    contents.append(','.join(zeros))
        except IOError:
            self.finished.emit('Error Opening {0}'.format(f))
            return
        except Exception as e:
            exc_type, exc_value, exc_traceback = sys.exc_info()
            self.finished.emit(f"{traceback.print_exception(exc_type, exc_value, exc_traceback)}")
            return
        try:
            #with open(outfile, 'w') as fo:
            #    fo.write('! {0} Processed into TUFLOW Format by ReFH2 to TUFLOW QGIS Plugin Tool\n'.format(self.inputs['output file']))
            #    fo.write('! Zero values have been inserted at the start and end of event\n'.format(self.inputs['output file']))
            #    fo.write(','.join(contents))
            # change to array
            d = [x.split(",") for x in ",".join(contents).split("\n")]
            h = d[0]
            a = np.array([[float(x) for x in y] for y in d[1:]])
            if iter == 0:
                self.data = np.copy(a)
                self.headers = h[:]
            else:
                self.data, a = self.makeEqualLength(self.data, a, fill=0)
                indexes = self.getModelIndexes(model, h)
                for i in indexes:
                    self.headers[i] = h[i]
                    self.data[:,i] = a[:,i]

            if iter + 1 == mIter:
                header = '! {0} Processed into TUFLOW Format by ReFH2 to TUFLOW QGIS Plugin Tool\n' \
                         '! Zero values have been inserted at the start and end of event\n' \
                         '{1}'.format(self.inputs['output file'], ','.join(self.headers))
                np.savetxt(outfile, self.data, fmt="%.3f", delimiter=",", newline="\n", header=header, comments="")

        except PermissionError:
            self.finished.emit('{0} Locked'.format(outfile))
            return
        except IOError:
            self.finished.emit('Error Opening {0}'.format(outfile))
            return
        except Exception:
            exc_type, exc_value, exc_traceback = sys.exc_info()
            self.finished.emit(f"{traceback.print_exception(exc_type, exc_value, exc_traceback)}")
    
    def createBcDbase(self, model=None, index=0, mIndex=1, model_type=None) -> None:
        """
        Create TUFLOW bc_dbase.csv
        based on user inputs i.e. catchment name
        
        :return: None
        """
        
        bc_dbase = os.path.join(os.path.dirname(self.inputs['output file']), 'bc_dbase.csv')

        #if index == 0:
            #self.bcdbaseContent.append('Name,Source,Column 1,Column 2')
        if self.inputs['do output rainfall'] and model_type == self.inputs['output hydrograph type']['rainfall']:
            if Refh2.GrossRainfall in self.inputs['output data']:
                self.bcdbaseContent.append('{0}_Gross,{1},Time (hr),{2}'.format(self.inputs['rainfall name'],
                                                                  self.inputs['source file'],
                                                                  self.inputs['design rainfall source column']))
            if Refh2.NetRainfall in self.inputs['output data']:
                self.bcdbaseContent.append('{0}_Net,{1},Time (hr),{2}'.format(self.inputs['rainfall name'],
                                                                  self.inputs['source file'],
                                                                  self.inputs['net rainfall source column']))
        if self.inputs['do output hydrograph'] and model_type == self.inputs['output hydrograph type']['hydrograph']:
            if Refh2.DirectRunoff in self.inputs['output data']:
                self.bcdbaseContent.append('{0}_Direct,{1},Time (hr),{2}'.format(self.inputs['inflow name'],
                                                                     self.inputs['source file'],
                                                                     self.inputs['direct runoff inflow source column']))
            if Refh2.BaseFlow in self.inputs['output data']:
                self.bcdbaseContent.append('{0}_Baseflow,{1},Time (hr),{2}'.format(self.inputs['inflow name'],
                                                                       self.inputs['source file'],
                                                                       self.inputs['baseflow inflow source column']))
            if Refh2.TotalRunoff in self.inputs['output data']:
                self.bcdbaseContent.append('{0}_Total,{1},Time (hr),{2}'.format(self.inputs['inflow name'],
                                                                    self.inputs['source file'],
                                                                    self.inputs['total inflow source column']))
        if index + 1 == mIndex:
            try:
                with open(bc_dbase, 'w') as fo:
                    fo.write('Name,Source,Column 1,Column 2\n')
                    fo.write('\n'.join(self.bcdbaseContent))
            except PermissionError:
                self.finished.emit('{0} Locked'.format(bc_dbase))
                return
            except IOError:
                self.finished.emit('Error Opening {0}'.format(bc_dbase))
                return
    
    def createTEF(self) -> None:
        """
        Create TUFLOW Event File (TEF)
        based on the user's selected
        return period(s).
        
        :return: None
        """

        # TEF file path
        tef = os.path.join(os.path.dirname(self.inputs['output file']), 'event_file.tef')
        
        # work out padding e.g. if 100y in return periods
        # all other return periods will be padded accordingly
        # e.g. 010y
        if self.inputs['zero padding'] == Refh2.AutoPad:
            # pad = len(str(max(self.inputs['return periods'])))
            pad = len(max([x.split('CC')[0] for x in self.inputs['return periods']]))
        elif self.inputs['zero padding'] == Refh2.NoPad:
            pad = 0
        else:
            pad = self.inputs['number zero padding']
        # rps = ['{0:0{1}d}'.format(x, pad) for x in sorted(self.inputs['return periods'])]  # sorted list with padding
        rps = []
        for rp in sorted(self.inputs['return periods'], key=lambda x: int(x.split('CC')[0]) if len(x.split('CC')) == 1 else int(x.split('CC')[0]) + 100000):
            x = rp.split('CC')
            if len(x) == 1:
                rpf = '{0:0{1}d}'.format(int(x[0]), pad)  # rp formatted
            else:
                rpf = '{0:0{1}d}CC{2}'.format(int(x[0]), pad, x[1])  # rp formatted
            rps.append(rpf)

        try:
            with open(tef, 'w') as fo:
                fo.write('! TEF Written by ReFH2 to TUFLOW QGIS Plugin Tool\n\n')
                fo.write('!! RAINFALL EVENTS !!\n')
                for rp in rps:
                    if 'CC' in rp:
                        x = rp.split('CC')
                        fo.write('Define Event == {0}yrCC{1}\n'.format(*x))
                        if float(x[1]) - float(int(float(x[1]))) != 0:
                            fo.write('    BC Event Source == ~ARI~ | {0} year {1:.1f} CC\n'.format(int(x[0]), float(x[1])))
                        else:
                            fo.write('    BC Event Source == ~ARI~ | {0} year {1} CC\n'.format(int(x[0]), int(float(x[1]))))
                    else:
                        fo.write('Define Event == {0}yr\n'.format(rp))
                        fo.write('    BC Event Source == ~ARI~ | {0} year\n'.format(int(rp)))
                    fo.write('End Define\n')
                    fo.write('!-------------------------------------\n')
                if self.inputs['durations'][0] is not None:
                    fo.write('\n!! DURATIONS !!\n')
                    for dur in self.inputs['durations']:
                        fo.write(f'Define Event == {dur.replace(":","-")}\n')
                        fo.write(f'    BC Event Source == ~DUR~ | {dur.replace(":","-")}\n')
                        fo.write('End Define\n')
                        fo.write('!-------------------------------------\n')
        except PermissionError:
            self.finished.emit('{0} Locked'.format(tef))
            return
        except IOError:
            self.finished.emit('Error Opening {0}'.format(tef))
            return

    def createGis(self) -> None:
        """
        Create TUFLOW GIS Layer(s)
        Use input GIS feature for data

        :return: None
        """

        if self.inputs['gis feature'] is not None:
            if self.inputs['output gis'] is not None:
                for gisOutput in self.inputs['output gis']:
                    fields = QgsFields()
                    feat = QgsFeature()
                    feat.setGeometry(self.inputs['gis feature'].geometry())
                    name = os.path.splitext(os.path.basename(self.inputs['output file']))[0]
                    if gisOutput == Refh2.RF:
                        outfile = os.path.join(os.path.dirname(self.inputs['output file']),
                                               '2d_rf_{0}_R.shp'.format(name))
                        fields.append(QgsField("Name", QT_STRING, len=100))
                        fields.append(QgsField("f1", QT_DOUBLE, len=15, prec=5))
                        fields.append(QgsField("f2", QT_DOUBLE, len=15, prec=5))
                        feat.setAttributes([self.inputs['rainfall name'], 1, 1])
                    elif gisOutput == Refh2.SA_RF:
                        outfile = os.path.join(os.path.dirname(self.inputs['output file']),
                                               '2d_sa_rf_{0}_R.shp'.format(name))
                        fields.append(QgsField("Name", QT_STRING, len=100))
                        fields.append(QgsField("Catchment_", QT_DOUBLE, len=15, prec=5))
                        fields.append(QgsField("Rain_Gauge", QT_DOUBLE, len=15, prec=5))
                        fields.append(QgsField("IL", QT_DOUBLE, len=15, prec=5))
                        fields.append(QgsField("CL", QT_DOUBLE, len=15, prec=5))
                        feat.setAttributes([self.inputs['rainfall name'], self.inputs['area'], 1., 0., 0.])
                    elif gisOutput == Refh2.SA:
                        outfile = os.path.join(os.path.dirname(self.inputs['output file']),
                                               '2d_sa_{0}_R.shp'.format(name))
                        fields.append(QgsField("Name", QT_STRING, len=100))
                        feat.setAttributes([self.inputs['inflow name']])
                    elif gisOutput == Refh2.BC_2d:
                        outfile = os.path.join(os.path.dirname(self.inputs['output file']),
                                               '2d_rf_{0}_L.shp'.format(name))
                        fields.append(QgsField("Type", QT_STRING, len=2))
                        fields.append(QgsField("Flags", QT_STRING, len=3))
                        fields.append(QgsField("Name", QT_STRING, len=100))
                        fields.append(QgsField("f", QT_DOUBLE, len=15, prec=5))
                        fields.append(QgsField("d", QT_DOUBLE, len=15, prec=5))
                        fields.append(QgsField("td", QT_DOUBLE, len=15, prec=5))
                        fields.append(QgsField("a", QT_DOUBLE, len=15, prec=5))
                        fields.append(QgsField("b", QT_DOUBLE, len=15, prec=5))
                        feat.setAttributes(['QT', "", self.inputs['inflow name'], 0., 0., 0., 0., 0.])
                    elif gisOutput == Refh2.BC_1d:
                        if self.inputs['gis geometry'] == QgsWkbTypes.PointGeometry:
                            outfile = os.path.join(os.path.dirname(self.inputs['output file']),
                                                   '1d_bc_{0}_P.shp'.format(name))
                        else:
                            outfile = os.path.join(os.path.dirname(self.inputs['output file']),
                                                   '1d_bc_{0}_R.shp'.format(name))
                        fields.append(QgsField("Type", QT_STRING, len=2))
                        fields.append(QgsField("Flags", QT_STRING, len=6))
                        fields.append(QgsField("Name", QT_STRING, len=50))
                        fields.append(QgsField("Descriptio", QT_STRING, len=250))
                        feat.setAttributes(['QT', "", self.inputs['inflow name'], ""])
                    writer = QgsVectorFileWriter(outfile, "UTF-8", fields, self.inputs['gis geometry'],
                                                 self.inputs['crs'], driverName="ESRI Shapefile")
                    if writer.hasError() != QgsVectorFileWriter.NoError:
                        self.finished.emit(writer.errorMessage())
                        return
                    writer.addFeature(feat)
                    del writer
    
    def findExe(self) -> str:
        """
        Find ReFH2.exe using the registry.
        
        :return: str exe path
        """
        
        self.locatingExe.emit()
        
        # does the user have a license - does not check if current
        try:
            key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Installer\UserData\S-1-5-18\Components"
            hKey = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key)
            for i in range(winreg.QueryInfoKey(hKey)[0]):
                hKey2 = winreg.OpenKey(hKey, winreg.EnumKey(hKey, i))
                if winreg.QueryInfoKey(hKey2)[1] == 1:  # only one value
                    if 'refh2.exe' == os.path.basename(winreg.EnumValue(hKey2, 0)[1].lower()):
                        return '{0}{1}RefH2CLI.exe'.format(os.path.dirname(winreg.EnumValue(hKey2, 0)[1]), os.path.sep)
        except Exception as e:
            return f'Unexpected error occurred locating ReFH2.exe - {e}'
        
        return "Error: Cannot Find ReFH2.exe"

    def getModelIndexes(self, model, header):
        """
        Returns index of relevant headers for model type.

        Example:
            model = "rainfall"
            return indexes for headers - "net rain" and "design rain"

        """

        indexes = []
        for i, h in enumerate(header):
            if model == "rainfall":
                if 'net rain' in h.lower():
                    indexes.append(i)
                elif 'design rain' in h.lower():
                    indexes.append(i)
            elif model == "hydrograph":
                if 'direct runoff' in h.lower():
                    indexes.append(i)
                elif 'baseflow' in h.lower():
                    indexes.append(i)
                elif 'total flow' in h.lower():
                    indexes.append(i)

        return indexes

    def makeEqualLength(self, a, b, fill=0):
        """
        Makes numpy qrrays equal length (based on largest).

        """

        shapeA = a.shape
        shapeB = b.shape

        if shapeA[0] > shapeB[0]:
            b = self.lengthenArrayAndFill(b, shapeA[0], fill)
        elif shapeA[0] < shapeB[0]:
            a = self.lengthenArrayAndFill(a, shapeB[0], fill)

        return a, b

    def lengthenArrayAndFill(self, a, length, fill):
        """
        lengthen array a to length and fill.

        """

        diff = length - a.shape[0]
        f = np.array([[fill for x in range(a.shape[1])] for y in range(diff)])
        b = np.append(a, f, axis=0)

        return b

