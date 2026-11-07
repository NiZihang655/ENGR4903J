//基础配置-----------------------------------------
uint8_t startindex;
uint8_t HSV_H; // 颜色控制
uint8_t HSV_V; // 亮度控制
uint8_t HSV_C; // 光珠色差，用于控制流水长度
bool Orientation = true;   //正反向流动变量
unsigned long previousBlinkTime = 0;
int blinkInterval = 30; // 默认启动灯带流动速度
unsigned char serialinData[9] = {}; // 从串口读取的数据
//udp通讯配置-----------------------------------------
#include <WiFi.h>  
#include <WiFiUdp.h>  
const char* ssid = "shapan";    // WiFi ssid
const char* password = "1029384756";   //WiFi password 
IPAddress staticIP(192, 168, 10, 115);  // 静态IP配置  
IPAddress gateway(192, 168, 10, 1);  // 静态网关
IPAddress subnet(255, 255, 255, 0);  // 静态子网掩码 
IPAddress dns(8, 8, 8, 8);   // 静态dns
IPAddress ComputerIP(192, 168, 10, 255);   // 返回ip
unsigned int localUdpPort = 8008;  // 本地UDP端口  
WiFiUDP udp;       //注册udp

char  replyPacket[] = "Hi, this is esp8266\n";  //发送的消息,仅支持英文
//灯带配置-----------------------------------------
#include <FastLED.h>       // 引入灯带库文件
#define LED_PIN 5         // 灯带引脚
#define NUM_LEDS 120      // 灯带长度，按照灯珠计算


CRGB leds[NUM_LEDS];
//建立一个正向流动的hsv色板
CHSVPalette16 myHSVPaletteUP = CHSVPalette16(CHSV(0, 255, 255), CHSV(0, 255, 128), CHSV(0, 255, 64), CHSV(0, 255, 0),
                                             CHSV(0, 255, 0), CHSV(0, 255, 0), CHSV(0, 255, 0), CHSV(0, 255, 0),
                                             CHSV(0, 255, 255), CHSV(0, 255, 128), CHSV(0, 255, 64), CHSV(0, 255, 0),
                                             CHSV(0, 255, 0), CHSV(0, 255, 0), CHSV(0, 255, 0), CHSV(0, 255, 0));
//建立一个反向流动的hsv色板
CHSVPalette16 myHSVPaletteDOWN = CHSVPalette16(CHSV(0, 255, 0), CHSV(0, 255, 0), CHSV(0, 255, 0), CHSV(0, 255, 0),
                                               CHSV(0, 255, 0), CHSV(0, 255, 64), CHSV(0, 255, 128), CHSV(0, 255, 255),
                                               CHSV(0, 255, 0), CHSV(0, 255, 0), CHSV(0, 255, 0), CHSV(0, 255, 0),
                                               CHSV(0, 255, 0), CHSV(0, 255, 64), CHSV(0, 255, 128), CHSV(0, 255, 255));

void setup()
{
    FastLED.addLeds<WS2812, LED_PIN, GRB>(leds, NUM_LEDS); // 灯带初始化
    Serial.begin(115200);   //串口初始化
    delay(500);          //延时
    Orientation = true;
    HSV_H = 180;
    HSV_V = 255;
    HSV_C = 7;
   
    // 设置静态IP  
     WiFi.config(staticIP, gateway, subnet,dns);  
     WiFi.begin(ssid, password);  
    while (WiFi.status() != WL_CONNECTED) {  
    delay(500);  
    Serial.print(".");  
  }  
  Serial.println("");  
  Serial.println("WiFi connected");  
  Serial.print("IP address: ");  
  Serial.println(WiFi.localIP());  
udp.begin(localUdpPort);  
}

void loop()
{

  unsigned long currentMillis = millis(); // 获取当前时间
  millisBlink(currentMillis);    // 灯带更新
  int packetSize = udp.parsePacket();  
  if (packetSize) {  
    char packetBuffer[255];  // 缓冲区用于存储接收到的数据  
    int len = udp.read(packetBuffer, 255);  
    if (len > 0) {  
      packetBuffer[len] = 0;  
      Serial.print("Received UDP packet: ");  
      Serial.println(packetBuffer);  
  
      Serial.print(" from ");  
      if(len==9)
      {
         for (int i = 0; i < len; i++) {  
        Serial.print(packetBuffer[i], DEC);  
        serialinData[i]=packetBuffer[i];
      }
      datas();
     

      }
     
    }  
  } 
}

void millisBlink(unsigned long currentTime)
{
    // 检查是否到达时间间隔
    if (currentTime - previousBlinkTime >= blinkInterval)
    {
        // 如果时间间隔达到了
        myHSVPaletteUP = CHSVPalette16(CHSV(HSV_H, 255, 255), CHSV(HSV_H, 255, 128), CHSV(HSV_H, 255, 64), CHSV(HSV_H, 255, 0),
                                       CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 0),
                                       CHSV(HSV_H, 255, 255), CHSV(HSV_H, 255, 128), CHSV(HSV_H, 255, 64), CHSV(HSV_H, 255, 0),
                                       CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 0));

        myHSVPaletteDOWN = CHSVPalette16(CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 0),
                                         CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 64), CHSV(HSV_H, 255, 128), CHSV(HSV_H, 255, 255),
                                         CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 0),

                                         CHSV(HSV_H, 255, 0), CHSV(HSV_H, 255, 64), CHSV(HSV_H, 255, 128), CHSV(HSV_H, 255, 255));
        if (Orientation == true)
        {
            startindex--;
            fill_palette(leds, NUM_LEDS, startindex, HSV_C, myHSVPaletteDOWN, HSV_V, LINEARBLEND);
            FastLED.show();
        }
        else
        {
            startindex++;
            fill_palette(leds, NUM_LEDS, startindex, HSV_C, myHSVPaletteUP, HSV_V, LINEARBLEND);
            FastLED.show();
        }

        previousBlinkTime = currentTime;
    }
}

// 下面是接收部分

#define DATA_FIRST 0xAA     //帧头
#define DATA_SECOND 0x01   //地址码
#define DATA_LAST 0xBB     //帧尾
//AA   01    01     01     77    FF     10    05    BB
//头  地址   功能   方向   色彩   亮度   长度   速度   尾


void datas()
{  
        if (serialinData[0] != DATA_FIRST)  //头
        {
            // 未收到合理的起始字节         
            return;
        }
        if (serialinData[1] != DATA_SECOND)  //地址
        {
            // 未收到合理的第二字节
            return;
        }
        if (serialinData[8] != DATA_LAST)   //尾
        {
            // 未收到合理的结束字节
            return;
        }
            // 灯光置位-----------------------------------------------------------------------------------------------------     
            // 方向选择
            if (serialinData[3] == 0x00)
            {
                Orientation = false;
            }
            if (serialinData[3] == 0x01)
            {
                Orientation = true;
            }
            // 色盘控制
            HSV_H = serialinData[4];
            // 亮度控制
            HSV_V = serialinData[5];
            // 光珠色差，用于控制流水长度
            HSV_C = serialinData[6];
            // 速度控制
            blinkInterval = serialinData[7];
            udp.beginPacket(ComputerIP,8009);
            udp.write(reinterpret_cast<const uint8_t*>(serialinData),9);//把数据写入发送缓冲区
            udp.endPacket();//发送数据
      

   
}
